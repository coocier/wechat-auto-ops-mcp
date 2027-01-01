import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { Config, TOOL_CATALOG, resolveConfig, selectEnabledTools } from '../dist/index.js'

const here = path.dirname(fileURLToPath(import.meta.url))
const repoRoot = path.resolve(here, '..', '..', '..')
const pySrc = path.join(repoRoot, 'src')

test('tool catalog has 100% parity with Python MCPDispatcher._build_tools_schema()', () => {
  const pyCode = [
    'import json, sys',
    'from wechat_ops_mcp.mcp_server import MCPDispatcher, MUTATING_CONFIG_TOOLS',
    'disp = MCPDispatcher()',
    'tools = disp._build_tools_schema(bound_account=None)',
    'print(json.dumps({"tools": tools, "mutating": sorted(MUTATING_CONFIG_TOOLS)}, ensure_ascii=False))',
  ].join('\n')

  const raw = execFileSync('python3', ['-c', pyCode], {
    env: { ...process.env, PYTHONPATH: pySrc },
    encoding: 'utf8',
  })
  const { tools: pyTools, mutating: pyMutating } = JSON.parse(raw)

  assert.equal(TOOL_CATALOG.length, 33, 'Expected exactly 33 tools in catalog')
  assert.equal(pyTools.length, 33, 'Expected exactly 33 tools in Python MCP server')

  const pyByName = new Map(pyTools.map(t => [t.name, t]))
  const tsByName = new Map(TOOL_CATALOG.map(t => [t.rawName, t]))

  assert.deepEqual(
    [...tsByName.keys()].sort(),
    [...pyByName.keys()].sort(),
    'TS catalog tool names must exactly match Python TOOL_SPECS',
  )

  const resolvedAll = resolveConfig({
    toolPrefix: '',
    toolGroups: { core: true, guides: true, logs: true, ruleIteration: true },
  })
  const enabledAll = new Map(selectEnabledTools(resolvedAll).map(t => [t.rawName, t]))

  for (const [name, pyTool] of pyByName.entries()) {
    const tsEntry = tsByName.get(name)
    const selected = enabledAll.get(name)
    assert.ok(tsEntry && selected, `Missing tool ${name}`)

    const pyProps = Object.keys(pyTool.inputSchema?.properties ?? {}).sort()
    const tsProps = Object.keys(selected.resolvedParameters).sort()
    assert.deepEqual(tsProps, pyProps, `Parameter keys mismatch for tool "${name}"`)

    const pyReq = [...(pyTool.inputSchema?.required ?? [])].sort()
    const tsReq = Object.entries(selected.resolvedParameters)
      .filter(([, spec]) => spec.required === true)
      .map(([k]) => k)
      .sort()
    assert.deepEqual(tsReq, pyReq, `Required fields mismatch for tool "${name}"`)
  }

  const tsMutating = TOOL_CATALOG.filter(t => t.mutatesConfig).map(t => t.rawName).sort()
  assert.deepEqual(tsMutating, pyMutating, 'mutatesConfig tools must match Python MUTATING_CONFIG_TOOLS')
})

test('Config schema contains zero secret fields', () => {
  const dict = Config.dict ?? {}
  const keys = Object.keys(dict)
  assert.ok(keys.length > 0, 'Config schema dict should be populated')

  const forbidden = /(secret|apikey|api_key|token|password|credential)/i
  for (const key of keys) {
    assert.equal(forbidden.test(key), false, `Config schema must never expose secret-like field "${key}"`)
  }
})

test('no tool exposes publish or delete-draft capability', () => {
  for (const entry of TOOL_CATALOG) {
    assert.equal(/publish/i.test(entry.rawName), false, `Forbidden publish tool: ${entry.rawName}`)
    assert.equal(/delete/i.test(entry.rawName), false, `Forbidden delete tool: ${entry.rawName}`)
  }
})

test('toolGroups, readonlyConfig, and account binding filter cleanly', () => {
  const defaultEnabled = selectEnabledTools(resolveConfig({}))
  assert.equal(defaultEnabled.length, 33, 'Default groups (core+guides+logs+ruleIteration) should expose all 33 tools')
  assert.equal(defaultEnabled.some(t => t.rawName === 'apply_rule_update'), true)

  const withoutRuleIteration = selectEnabledTools(resolveConfig({
    toolGroups: { ruleIteration: false },
  }))
  assert.equal(withoutRuleIteration.length, 28, 'Disabling ruleIteration should expose 28 tools')
  assert.equal(withoutRuleIteration.some(t => t.rawName === 'apply_rule_update'), false)

  const coreOnly = selectEnabledTools(resolveConfig({
    toolGroups: { core: true, guides: false, logs: false, ruleIteration: false },
  }))
  assert.equal(coreOnly.length, 14)

  const readonlyAll = selectEnabledTools(resolveConfig({
    readonlyConfig: true,
    toolGroups: { core: true, guides: true, logs: true, ruleIteration: true },
  }))
  assert.equal(readonlyAll.some(t => t.rawName === 'upsert_account_config'), false)
  assert.equal(readonlyAll.some(t => t.rawName === 'apply_rule_update'), false)
  assert.equal(readonlyAll.some(t => t.rawName === 'rollback_rule_update'), false)

  const bound = selectEnabledTools(resolveConfig({ account: 'demo-acct' }))
  const pushTietu = bound.find(t => t.rawName === 'push_wechat_tietu')
  assert.ok(pushTietu)
  assert.equal(pushTietu.resolvedParameters.account_id.required, undefined)
  assert.match(pushTietu.resolvedParameters.account_id.description, /demo-acct/)
})
