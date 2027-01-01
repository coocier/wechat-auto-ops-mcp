import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { marketInstallTarget, parseMarketIndex } from '@deepseek-ai/dsh-plugin-market-index'

const here = path.dirname(fileURLToPath(import.meta.url))
const pluginRoot = path.resolve(here, '..')

test('market/index.json passes official Format 1 validator', () => {
  const indexPath = path.join(pluginRoot, 'market', 'index.json')
  const pkgPath = path.join(pluginRoot, 'package.json')
  const rawIndex = JSON.parse(fs.readFileSync(indexPath, 'utf8'))
  const pkg = JSON.parse(fs.readFileSync(pkgPath, 'utf8'))

  const parsed = parseMarketIndex(
    rawIndex,
    'https://raw.githubusercontent.com/coocier/wechat-auto-ops-mcp/main/packages/dsh-plugin/market/index.json',
  )
  assert.equal(parsed.format, 1)
  assert.equal(parsed.plugins.length, 1)

  const plugin = parsed.plugins[0]
  assert.equal(plugin.name, pkg.name)
  assert.equal(plugin.versions[0].version, pkg.version)
  assert.equal(plugin.versions[0].engines.dsh, pkg.engines.dsh)

  const target = marketInstallTarget(plugin.name, plugin.versions[0])
  assert.equal(target.spec, `${pkg.name}@${pkg.version}`)
})
