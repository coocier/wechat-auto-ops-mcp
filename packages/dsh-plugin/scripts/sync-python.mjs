import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const scriptDir = path.dirname(fileURLToPath(import.meta.url))
const pluginRoot = path.resolve(scriptDir, '..')
const repoRoot = path.resolve(pluginRoot, '..', '..')

const srcPythonDir = path.join(repoRoot, 'src', 'wechat_ops_mcp')
const destPythonRoot = path.join(pluginRoot, 'python')
const destPythonDir = path.join(destPythonRoot, 'wechat_ops_mcp')
const srcLicense = path.join(repoRoot, 'LICENSE')
const destLicense = path.join(pluginRoot, 'LICENSE')

function shouldCopy(srcPath) {
  const base = path.basename(srcPath)
  if (base === '__pycache__' || base === '.DS_Store') return false
  if (base.endsWith('.pyc') || base.endsWith('.pyo')) return false
  return true
}

if (!fs.existsSync(srcPythonDir)) {
  console.error(`Source Python package not found: ${srcPythonDir}`)
  process.exit(1)
}

fs.rmSync(destPythonRoot, { recursive: true, force: true })
fs.mkdirSync(destPythonRoot, { recursive: true })
fs.cpSync(srcPythonDir, destPythonDir, {
  recursive: true,
  filter: shouldCopy,
})

for (const required of ['__main__.py', 'mcp_server.py', 'cli.py']) {
  const target = path.join(destPythonDir, required)
  if (!fs.existsSync(target)) {
    console.error(`Missing required Python file after sync: ${target}`)
    process.exit(1)
  }
}

if (fs.existsSync(srcLicense)) {
  fs.copyFileSync(srcLicense, destLicense)
}

console.error(`Synced Python core -> ${destPythonDir}`)
