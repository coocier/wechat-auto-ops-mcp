import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { Context } from '@deepseek-ai/cordis'
import ToolsService from '@deepseek-ai/dsh-tools'
import { NativeToolRegistry } from '@deepseek-ai/dsh-tools/pipeline'
import { apply as applyWeChatOps, WeChatOpsBridge, resolveConfig } from '../dist/index.js'

const here = path.dirname(fileURLToPath(import.meta.url))
const pluginRoot = path.resolve(here, '..')

// Minimal valid 1x1 transparent PNG
const ONE_PIXEL_PNG_B64 =
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII='

function isPidAlive(pid) {
  try {
    process.kill(pid, 0)
    return true
  } catch {
    return false
  }
}

test('npm pack tarball contains only clean runtime files', () => {
  const packDir = fs.mkdtempSync(path.join(os.tmpdir(), 'dsh-wxops-pack-'))
  const npmCache = path.join(packDir, 'npm-cache')
  try {
    const out = execFileSync('npm', ['pack', '--json', '--ignore-scripts', '--pack-destination', packDir], {
      cwd: pluginRoot,
      env: { ...process.env, npm_config_cache: npmCache },
      encoding: 'utf8',
    })
    const [{ filename, files }] = JSON.parse(out)
    assert.ok(fs.existsSync(path.join(packDir, filename)))
    const entryPaths = files.map(f => f.path)

    for (const required of [
      'package.json',
      'cordis.patch.yml',
      'dist/index.js',
      'dist/index.d.ts',
      'python/wechat_ops_mcp/mcp_server.py',
      'python/wechat_ops_mcp/__main__.py',
      'python/wechat_ops_mcp/assets/templates/secrets.example.json',
      'README.md',
      'LICENSE',
    ]) {
      assert.ok(entryPaths.includes(required), `Missing required tarball entry: ${required}`)
    }

    for (const entry of entryPaths) {
      assert.equal(entry.startsWith('src/'), false, `Unexpected src/ file in tarball: ${entry}`)
      assert.equal(entry.startsWith('test/'), false, `Unexpected test/ file in tarball: ${entry}`)
      assert.equal(entry.startsWith('node_modules/'), false, `Unexpected node_modules/ file: ${entry}`)
      assert.equal(entry.includes('__pycache__'), false, `Unexpected __pycache__ file: ${entry}`)
      assert.equal(/(^|\/)secrets\//i.test(entry), false, `Unexpected secrets/ directory file: ${entry}`)
      assert.equal(/mcp_accounts\.json$/i.test(entry), false, `Unexpected real credential file: ${entry}`)
      assert.equal(/(^|\/)\.env(\.|$)/i.test(entry), false, `Unexpected .env file: ${entry}`)
      assert.equal(/\.(key|pem)$/i.test(entry), false, `Unexpected private key file: ${entry}`)
    }
  } finally {
    fs.rmSync(packDir, { recursive: true, force: true })
  }
})

test('real Cordis + ToolsService E2E: cold start -> upsert -> local_export outbox -> guidance -> clean dispose', async () => {
  const opsHome = fs.mkdtempSync(path.join(os.tmpdir(), 'dsh-wxops-home-'))
  const imgPath = path.join(opsHome, 'sample.png')
  fs.writeFileSync(imgPath, Buffer.from(ONE_PIXEL_PNG_B64, 'base64'))

  const registeredSections = []
  const ctx = new Context()
  try {
    ctx.provide('systemPrompt', {
      tools: () => () => {},
      section: (sec) => {
        registeredSections.push(sec)
        return () => {}
      },
    })
    await ctx.plugin(ToolsService)
    const root = new NativeToolRegistry()
    ctx.tools.setRoot(root)

    await ctx.plugin(
      { name: 'wechat-ops', inject: ['tools'], apply: applyWeChatOps },
      {
        pythonPath: 'python3',
        opsHome,
        deliveryMode: 'local_export',
        enableGuidance: true,
        enableScheduleGuidance: true,
      },
    )

    const registeredNames = ctx.tools.getAll().map(t => t.name)
    assert.ok(registeredNames.includes('wechat_ops_onboarding_status'))
    assert.ok(registeredNames.includes('wechat_ops_upsert_account_config'))
    assert.ok(registeredNames.includes('wechat_ops_push_wechat_tietu'))
    assert.ok(registeredNames.includes('wechat_ops_apply_rule_update'))
    assert.equal(registeredNames.length, 33)

    assert.equal(registeredSections.length, 1)
    assert.equal(registeredSections[0].name, 'plugin:wechat-ops')
    assert.equal(registeredSections[0].interpolate, false)
    assert.match(registeredSections[0].text, /@deepseek-ai\/dsh-schedule/)
    assert.match(registeredSections[0].text, /AppSecret/)

    const runCall = async (name, args) => {
      const controller = new AbortController()
      const batch = await ctx.tools.execute({
        calls: [{ type: 'tool-call', id: `call-${name}`, name, arguments: JSON.stringify(args) }],
        signal: controller.signal,
      })
      const outcome = batch.results[0].result
      assert.equal(outcome.isError, false, `Tool ${name} failed: ${JSON.stringify(outcome)}`)
      return outcome.content.map(b => b.text).join('\n')
    }

    // 1. Cold start onboarding_status
    const onboardText = await runCall('wechat_ops_onboarding_status', {})
    assert.match(onboardText, /unconfigured/)

    // 2. Create demo account
    const upsertText = await runCall('wechat_ops_upsert_account_config', {
      account_id: 'dsh-demo',
      name: 'DSH 实测号',
      preset: 'tech-indie',
      description: 'DeepSeek Harness 端到端测试账号',
    })
    assert.match(upsertText, /dsh-demo/)

    // 3. Export a tietu draft bundle via local file path (3+ paragraphs per preset rule)
    const exportText = await runCall('wechat_ops_push_wechat_tietu', {
      account_id: 'dsh-demo',
      title: 'DSH 插件端到端验收测试',
      content: [
        '第一段：这是一条由 @leecoocie/dsh-wechat-ops 在隔离测试目录生成的贴图草稿成品包，用于验证 DeepSeek Harness 经 stdio MCP 桥接调用 Python 核心的完整链路。',
        '第二段：本次实测覆盖冷启动状态检查、幂等建号配置、本地图片路径零上下文透传以及 Outbox 导出落盘，不触发任何微信线上发布或删稿操作。',
        '第三段：导出完成后请核对 outbox 目录中的成品包文件与核对卡内容，确认插件卸载后不残留子进程，所有凭证继续只保存在本机 0600 权限文件。\n#DeepSeekHarness #公众号运营 #自动化测试',
      ].join('\n\n'),
      image_base64: imgPath,
    })
    assert.match(exportText, /local_export|outbox|exported/i)

    // Verify real outbox artifacts exist on disk (including payload/checklist files)
    const outboxDir = path.join(opsHome, 'outbox')
    assert.ok(fs.existsSync(outboxDir), 'outbox directory should exist')
    const outboxEntries = fs.readdirSync(outboxDir)
    assert.ok(outboxEntries.length > 0, 'outbox should contain at least one exported job')
    const jobFiles = fs.readdirSync(outboxDir, { recursive: true }).map(String)
    assert.ok(jobFiles.some(f => f.endsWith('.json') || f.endsWith('.md')), `Expected exported artifact files in ${JSON.stringify(jobFiles)}`)
  } finally {
    await ctx.fiber.dispose()
    fs.rmSync(opsHome, { recursive: true, force: true })
  }
})

test('bridge dispose cleanly terminates spawned Python process', async () => {
  const opsHome = fs.mkdtempSync(path.join(os.tmpdir(), 'dsh-wxops-pid-'))
  const bridge = new WeChatOpsBridge(resolveConfig({ opsHome, deliveryMode: 'local_export' }))
  try {
    const text = await bridge.callTool('onboarding_status', {})
    assert.match(text, /unconfigured/)
    const pid = bridge.activePid
    assert.ok(typeof pid === 'number' && pid > 0, 'Expected active Python PID')
    assert.equal(isPidAlive(pid), true)

    await bridge.dispose()
    await new Promise(r => setTimeout(r, 150))
    assert.equal(isPidAlive(pid), false, `Python process ${pid} should have exited after dispose()`)
  } finally {
    await bridge.dispose()
    fs.rmSync(opsHome, { recursive: true, force: true })
  }
})
