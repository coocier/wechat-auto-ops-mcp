import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const pluginRoot = path.resolve(here, '..')
const dshBin = path.join(pluginRoot, 'node_modules', '@deepseek-ai', 'dsh', 'lib', 'bin.js')

test('real dsh plugin CLI installs and removes packed tarball cleanly in isolated DSH_HOME', () => {
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'dsh-wxops-cli-'))
  const dshHome = path.join(tmpRoot, 'dsh-home')
  const packDir = path.join(tmpRoot, 'pack')
  const npmCache = path.join(tmpRoot, 'npm-cache')
  fs.mkdirSync(dshHome, { recursive: true })
  fs.mkdirSync(packDir, { recursive: true })

  try {
    const out = execFileSync('npm', ['pack', '--json', '--ignore-scripts', '--pack-destination', packDir], {
      cwd: pluginRoot,
      env: { ...process.env, npm_config_cache: npmCache },
      encoding: 'utf8',
    })
    const [{ filename }] = JSON.parse(out)
    const tarball = path.join(packDir, filename)

    const env = { ...process.env, DSH_HOME: dshHome }
    execFileSync(process.execPath, [dshBin, 'plugin', '--profile', 'wxops-test', 'add', tarball], {
      env,
      encoding: 'utf8',
      stdio: 'pipe',
    })

    const profilePkgPath = path.join(dshHome, 'profiles', 'wxops-test', 'package.json')
    assert.ok(fs.existsSync(profilePkgPath), 'Profile package.json should exist after dsh plugin add')
    const profilePkg = JSON.parse(fs.readFileSync(profilePkgPath, 'utf8'))
    assert.ok(
      profilePkg.dependencies?.['@leecoocie/dsh-wechat-ops'],
      'Profile dependencies should include @leecoocie/dsh-wechat-ops',
    )
    assert.ok(
      profilePkg.dsh?.profile?.bundles?.includes('@leecoocie/dsh-wechat-ops'),
      'Profile dsh.profile.bundles should include @leecoocie/dsh-wechat-ops',
    )

    execFileSync(process.execPath, [dshBin, 'plugin', '--profile', 'wxops-test', 'remove', '@leecoocie/dsh-wechat-ops'], {
      env,
      encoding: 'utf8',
      stdio: 'pipe',
    })

    const afterPkg = JSON.parse(fs.readFileSync(profilePkgPath, 'utf8'))
    assert.equal(afterPkg.dependencies?.['@leecoocie/dsh-wechat-ops'], undefined)
    assert.equal(
      (afterPkg.dsh?.profile?.bundles ?? []).includes('@leecoocie/dsh-wechat-ops'),
      false,
      'Bundle entry should be removed after dsh plugin remove',
    )
  } finally {
    fs.rmSync(tmpRoot, { recursive: true, force: true })
  }
})
