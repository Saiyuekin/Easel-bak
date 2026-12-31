import assert from 'node:assert/strict'
import { execFile } from 'node:child_process'
import { existsSync, mkdtempSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { createServer } from 'node:http'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { promisify } from 'node:util'
import { PLUGIN_ROOT } from './helpers.mjs'
import { TOKEN_ENV, readEnvValue, upsertEnvVar } from '../scripts/easel-dsh.mjs'

const execFileAsync = promisify(execFile)
const SCRIPT = join(PLUGIN_ROOT, 'scripts', 'easel-dsh.mjs')

function cleanEnv(extra = {}) {
  const env = { ...process.env, ...extra }
  if (!('EASEL_AGENT_TOKEN' in extra)) delete env.EASEL_AGENT_TOKEN
  if (!('EASEL_ROOT' in extra)) delete env.EASEL_ROOT
  return env
}

test('upsertEnvVar creates, updates and preserves other lines', () => {
  const root = mkdtempSync(join(tmpdir(), 'easel-cli-'))
  writeFileSync(join(root, '.env'), 'FOO=bar\nEASEL_AGENT_TOKEN=old\nBAZ="qux"\n', 'utf8')
  upsertEnvVar(root, TOKEN_ENV, 'new-token')
  const text = readFileSync(join(root, '.env'), 'utf8')
  assert.match(text, /^FOO=bar$/m)
  assert.match(text, /^EASEL_AGENT_TOKEN=new-token$/m)
  assert.match(text, /^BAZ="qux"$/m)
  assert.equal(readEnvValue(root, TOKEN_ENV), 'new-token')

  const empty = mkdtempSync(join(tmpdir(), 'easel-cli-'))
  upsertEnvVar(empty, TOKEN_ENV, 'fresh')
  assert.equal(readEnvValue(empty, TOKEN_ENV), 'fresh')
})

test('install-token generates once and --force rotates', async () => {
  const root = mkdtempSync(join(tmpdir(), 'easel-cli-'))
  const first = await execFileAsync(process.execPath, [SCRIPT, 'install-token', '--root', root], { env: cleanEnv() })
  assert.match(first.stdout, /已生成 EASEL_AGENT_TOKEN/)
  const token1 = readEnvValue(root, TOKEN_ENV)
  assert.match(token1, /^[0-9a-f]{48}$/)

  const second = await execFileAsync(process.execPath, [SCRIPT, 'install-token', '--root', root], { env: cleanEnv() })
  assert.match(second.stdout, /已存在 EASEL_AGENT_TOKEN/)
  assert.equal(readEnvValue(root, TOKEN_ENV), token1)

  await execFileAsync(process.execPath, [SCRIPT, 'install-token', '--root', root, '--force'], { env: cleanEnv() })
  const token2 = readEnvValue(root, TOKEN_ENV)
  assert.notEqual(token2, token1)
})

test('doctor and status talk to a fake Engine over loopback', async () => {
  const root = mkdtempSync(join(tmpdir(), 'easel-cli-'))
  const skillsDir = join(root, 'skills', 'builtin', 'demo')
  mkdirSync(skillsDir, { recursive: true })
  writeFileSync(join(skillsDir, 'SKILL.md'), '---\nname: demo\ndescription: demo skill\n---\n')
  const token = 'faketoken-1234567890'
  upsertEnvVar(root, TOKEN_ENV, token)

  const server = createServer((req, res) => {
    if (req.url === '/api/agent/status' && req.headers['x-easel-token'] === token) {
      res.writeHead(200, { 'content-type': 'application/json' })
      res.end(JSON.stringify({ ok: true, runtime: 'deepseek', skillsCount: 118 }))
      return
    }
    res.writeHead(401, { 'content-type': 'application/json' })
    res.end(JSON.stringify({ detail: 'bad token' }))
  })
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve))
  const url = `http://127.0.0.1:${server.address().port}`
  try {
    const status = await execFileAsync(process.execPath, [SCRIPT, 'status', '--root', root, '--url', url], { env: cleanEnv() })
    const parsed = JSON.parse(status.stdout)
    assert.equal(parsed.ok, true)
    assert.equal(parsed.runtime, 'deepseek')

    const doctor = await execFileAsync(process.execPath, [SCRIPT, 'doctor', '--root', root, '--url', url], { env: cleanEnv() })
    assert.match(doctor.stdout, /✓ token/)
    assert.match(doctor.stdout, /✓ Engine 可访问/)
    assert.match(doctor.stdout, /✓ 技能目录/)
    assert.match(doctor.stdout, /✓ 入口技能/)
  } finally {
    server.close()
  }
})

test('doctor fails when token is missing or engine unreachable', async () => {
  const root = mkdtempSync(join(tmpdir(), 'easel-cli-'))
  let failed = false
  try {
    await execFileAsync(process.execPath, [SCRIPT, 'doctor', '--root', root, '--url', 'http://127.0.0.1:9'], { env: cleanEnv() })
  } catch (error) {
    failed = true
    assert.match(String(error.stdout || ''), /✗ token/)
  }
  assert.ok(failed, 'doctor should exit non-zero without a token')

  upsertEnvVar(root, TOKEN_ENV, 'tok')
  let unreachable = false
  try {
    await execFileAsync(process.execPath, [SCRIPT, 'doctor', '--root', root, '--url', 'http://127.0.0.1:9'], { env: cleanEnv() })
  } catch (error) {
    unreachable = true
    assert.match(String(error.stdout || ''), /✗ Engine 可访问/)
  }
  assert.ok(unreachable, 'doctor should exit non-zero when the engine is unreachable')
  assert.ok(existsSync(join(root, '.env')))
})
