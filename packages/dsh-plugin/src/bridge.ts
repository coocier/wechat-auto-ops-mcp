import { spawn, type ChildProcessWithoutNullStreams } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import readline from 'node:readline'
import { fileURLToPath } from 'node:url'
import type { ResolvedConfig } from './config.js'

interface JsonRpcResponse {
  jsonrpc?: string
  id?: number | string | null
  result?: unknown
  error?: { code?: number; message?: string }
}

interface PendingRequest {
  resolve: (value: unknown) => void
  reject: (err: Error) => void
  timer: NodeJS.Timeout
}

interface ToolCallResult {
  content?: Array<{ type?: string; text?: string }>
  isError?: boolean
}

const DEFAULT_PROTOCOL_VERSION = '2025-03-26'
const MAX_STDERR_LINES = 40

export function resolveBundledPythonDir(): string {
  const here = path.dirname(fileURLToPath(import.meta.url))
  const candidates = [
    path.resolve(here, '..', 'python'),
    path.resolve(here, '..', '..', '..', 'src'),
  ]
  for (const dir of candidates) {
    if (fs.existsSync(path.join(dir, 'wechat_ops_mcp', 'mcp_server.py'))) {
      return dir
    }
  }
  throw new Error(
    `wechat-ops-mcp Python core not found (checked: ${candidates.join(', ')}). Run \`npm run sync:python\` before starting.`,
  )
}

export class WeChatOpsBridge {
  private readonly config: ResolvedConfig
  private readonly pythonDir: string
  private proc: ChildProcessWithoutNullStreams | undefined
  private rl: readline.Interface | undefined
  private initPromise: Promise<void> | undefined
  private nextId = 1
  private readonly pending = new Map<number, PendingRequest>()
  private readonly stderrLines: string[] = []
  private disposed = false

  constructor(config: ResolvedConfig, pythonDir?: string) {
    this.config = config
    this.pythonDir = pythonDir ?? resolveBundledPythonDir()
  }

  get activePid(): number | undefined {
    return this.proc?.pid
  }

  private buildEnv(): NodeJS.ProcessEnv {
    const env: NodeJS.ProcessEnv = { ...process.env }
    const existingPyPath = env.PYTHONPATH
    env.PYTHONPATH = existingPyPath
      ? `${this.pythonDir}${path.delimiter}${existingPyPath}`
      : this.pythonDir
    env.PYTHONUNBUFFERED = '1'
    env.PYTHONUTF8 = '1'

    if (this.config.opsHome) env.WECHAT_OPS_HOME = this.config.opsHome
    if (this.config.deliveryMode) env.WECHAT_DELIVERY_MODE = this.config.deliveryMode
    if (this.config.readonlyConfig) env.MCP_READONLY_CONFIG = '1'
    if (this.config.wechatApiBase) env.WECHAT_API_BASE = this.config.wechatApiBase
    if (this.config.wechatProxyUrl) env.WECHAT_PROXY_URL = this.config.wechatProxyUrl
    if (this.config.sshHost) env.WECHAT_SSH_HOST = this.config.sshHost
    if (this.config.sshUser) env.WECHAT_SSH_USER = this.config.sshUser
    if (this.config.sshPort !== undefined) env.WECHAT_SSH_PORT = String(this.config.sshPort)
    if (this.config.sshKeyPath) env.WECHAT_SSH_KEY = this.config.sshKeyPath
    return env
  }

  private buildArgs(): string[] {
    const args = ['-m', 'wechat_ops_mcp']
    if (this.config.opsHome) {
      args.push('--home', this.config.opsHome)
    }
    args.push('serve')
    if (this.config.account) {
      args.push('--account', this.config.account)
    }
    return args
  }

  private stderrTail(): string {
    if (this.stderrLines.length === 0) return ''
    return `\nstderr:\n${this.stderrLines.join('\n')}`
  }

  private rejectAllPending(err: Error): void {
    for (const [id, entry] of this.pending.entries()) {
      clearTimeout(entry.timer)
      entry.reject(err)
      this.pending.delete(id)
    }
  }

  private async ensureStarted(): Promise<void> {
    if (this.disposed) {
      throw new Error('wechat-ops bridge has been disposed')
    }
    if (this.proc && !this.proc.killed && this.initPromise) {
      return this.initPromise
    }

    this.stderrLines.length = 0
    const child = spawn(this.config.pythonPath, this.buildArgs(), {
      stdio: ['pipe', 'pipe', 'pipe'],
      env: this.buildEnv(),
    })
    this.proc = child

    child.stderr.setEncoding('utf8')
    child.stderr.on('data', (chunk: string) => {
      for (const line of chunk.split(/\r?\n/)) {
        if (!line.trim()) continue
        this.stderrLines.push(line)
        if (this.stderrLines.length > MAX_STDERR_LINES) {
          this.stderrLines.shift()
        }
      }
    })

    const rl = readline.createInterface({ input: child.stdout, crlfDelay: Infinity })
    this.rl = rl
    rl.on('line', (line: string) => {
      const trimmed = line.trim()
      if (!trimmed) return
      let msg: JsonRpcResponse
      try {
        msg = JSON.parse(trimmed) as JsonRpcResponse
      } catch {
        return
      }
      if (msg.id === undefined || msg.id === null) return
      const key = Number(msg.id)
      const pending = this.pending.get(key)
      if (!pending) return
      this.pending.delete(key)
      clearTimeout(pending.timer)
      if (msg.error) {
        pending.reject(new Error(`wechat-ops MCP error (${msg.error.code ?? -1}): ${msg.error.message ?? 'unknown'}`))
      } else {
        pending.resolve(msg.result)
      }
    })

    child.on('error', (err: Error) => {
      if (this.proc === child) {
        this.proc = undefined
        this.initPromise = undefined
      }
      this.rejectAllPending(
        new Error(`Failed to launch "${this.config.pythonPath}" for wechat-ops MCP (requires Python >= 3.9): ${err.message}${this.stderrTail()}`),
      )
    })

    child.on('exit', (code, signal) => {
      rl.close()
      if (this.rl === rl) this.rl = undefined
      if (this.proc === child) {
        this.proc = undefined
        this.initPromise = undefined
      }
      if (this.pending.size > 0) {
        this.rejectAllPending(
          new Error(`wechat-ops MCP process exited unexpectedly (code=${String(code)}, signal=${String(signal)})${this.stderrTail()}`),
        )
      }
    })

    this.initPromise = this.request('initialize', {
      protocolVersion: DEFAULT_PROTOCOL_VERSION,
      capabilities: {},
      clientInfo: { name: 'dsh-wechat-ops', version: '0.1.1' },
    }).then(() => {
      this.notify('notifications/initialized', {})
    }).catch(async (err: unknown) => {
      await this.disposeProcess(child)
      if (this.proc === child) {
        this.proc = undefined
        this.initPromise = undefined
      }
      throw err
    })

    return this.initPromise
  }

  private notify(method: string, params: Record<string, unknown>): void {
    const child = this.proc
    if (!child || !child.stdin.writable) return
    child.stdin.write(`${JSON.stringify({ jsonrpc: '2.0', method, params })}\n`)
  }

  private request(method: string, params: Record<string, unknown>, signal?: AbortSignal): Promise<unknown> {
    const child = this.proc
    if (!child || !child.stdin.writable) {
      return Promise.reject(new Error(`wechat-ops MCP stdin is not writable${this.stderrTail()}`))
    }
    if (signal?.aborted) {
      return Promise.reject(new Error('wechat-ops MCP request aborted'))
    }

    const id = this.nextId++
    return new Promise<unknown>((resolve, reject) => {
      const cleanupAbort = (): void => {
        if (signal) signal.removeEventListener('abort', onAbort)
      }
      const onAbort = (): void => {
        const entry = this.pending.get(id)
        if (!entry) return
        this.pending.delete(id)
        clearTimeout(entry.timer)
        cleanupAbort()
        reject(new Error(`wechat-ops MCP request "${method}" aborted`))
      }
      const timer = setTimeout(() => {
        this.pending.delete(id)
        cleanupAbort()
        reject(new Error(`wechat-ops MCP request "${method}" timed out after ${this.config.requestTimeoutMs}ms${this.stderrTail()}`))
      }, this.config.requestTimeoutMs)
      timer.unref?.()

      this.pending.set(id, {
        resolve: (value) => {
          cleanupAbort()
          resolve(value)
        },
        reject: (err) => {
          cleanupAbort()
          reject(err)
        },
        timer,
      })

      if (signal) {
        signal.addEventListener('abort', onAbort, { once: true })
      }

      const payload = JSON.stringify({ jsonrpc: '2.0', id, method, params })
      child.stdin.write(`${payload}\n`, (writeErr) => {
        if (writeErr) {
          const entry = this.pending.get(id)
          if (!entry) return
          this.pending.delete(id)
          clearTimeout(entry.timer)
          cleanupAbort()
          reject(writeErr)
        }
      })
    })
  }

  async listTools(signal?: AbortSignal): Promise<unknown[]> {
    await this.ensureStarted()
    const res = (await this.request('tools/list', {}, signal)) as { tools?: unknown[] } | undefined
    return Array.isArray(res?.tools) ? res.tools : []
  }

  async callTool(rawName: string, args: Record<string, unknown>, signal?: AbortSignal): Promise<string> {
    await this.ensureStarted()
    const res = (await this.request(
      'tools/call',
      { name: rawName, arguments: args },
      signal,
    )) as ToolCallResult | undefined

    const text = Array.isArray(res?.content)
      ? res.content
          .map(block => (typeof block?.text === 'string' ? block.text : ''))
          .filter(Boolean)
          .join('\n')
      : ''

    if (res?.isError) {
      throw new Error(text || `wechat-ops tool "${rawName}" failed`)
    }
    return text || '(empty response)'
  }

  private async disposeProcess(child: ChildProcessWithoutNullStreams): Promise<void> {
    if (child.exitCode !== null || child.signalCode !== null) return
    await new Promise<void>((resolve) => {
      const killTimer = setTimeout(() => {
        try {
          child.kill('SIGKILL')
        } catch {
          // ignore
        }
      }, 2000)
      killTimer.unref?.()

      child.once('exit', () => {
        clearTimeout(killTimer)
        resolve()
      })

      try {
        child.stdin.end()
      } catch {
        // ignore
      }
      try {
        child.kill('SIGTERM')
      } catch {
        clearTimeout(killTimer)
        resolve()
      }
    })
  }

  async dispose(): Promise<void> {
    this.disposed = true
    this.rejectAllPending(new Error('wechat-ops bridge disposed'))
    if (this.rl) {
      this.rl.close()
      this.rl = undefined
    }
    const child = this.proc
    this.proc = undefined
    this.initPromise = undefined
    if (child) {
      await this.disposeProcess(child)
    }
  }
}
