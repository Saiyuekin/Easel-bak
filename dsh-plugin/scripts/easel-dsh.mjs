#!/usr/bin/env node
// easel-dsh — Easel dsh 插件连接小工具：
//   install-token [--root <Easel 根目录>] [--force]   生成/写入 EASEL_AGENT_TOKEN 到 <root>/.env
//   status        [--root <dir>] [--url <engineUrl>]  打印 Engine /api/agent/status 摘要
//   doctor        [--root <dir>] [--url <engineUrl>]  体检：token、Engine 连通性、技能目录
//   help
import { randomBytes } from 'node:crypto'
import { chmodSync, existsSync, readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const SCRIPT_DIR = dirname(fileURLToPath(import.meta.url))
const PLUGIN_ROOT = dirname(SCRIPT_DIR)
export const TOKEN_ENV = 'EASEL_AGENT_TOKEN'
export const DEFAULT_ENGINE_URL = 'http://127.0.0.1:7860'

export function parseArgs(argv) {
  const args = [...argv]
  const command = (args[0] && !args[0].startsWith('-')) ? args.shift() : 'help'
  const flags = {}
  for (let index = 0; index < args.length; index += 1) {
    const token = args[index]
    if (!token.startsWith('--')) continue
    const key = token.slice(2)
    if (key === 'force') { flags.force = true; continue }
    const next = args[index + 1]
    if (next !== undefined && !next.startsWith('--')) { flags[key] = next; index += 1 }
  }
  return { command, flags }
}

export function readEnvValue(root, name) {
  try {
    const text = readFileSync(join(resolve(root), '.env'), 'utf8')
    for (const line of text.split(/\r?\n/)) {
      const match = line.trim().match(new RegExp(`^${name}\\s*=\\s*(.*)$`))
      if (match) return match[1].trim().replace(/^['"]|['"]$/g, '').trim()
    }
  } catch { /* .env may not exist */ }
  return ''
}

/** Insert or replace NAME=value in <root>/.env, preserving other lines. */
export function upsertEnvVar(root, name, value) {
  const file = join(resolve(root), '.env')
  let text = ''
  try { text = readFileSync(file, 'utf8') } catch { /* create new */ }
  const lines = text ? text.replace(/\r\n/g, '\n').split('\n') : []
  let replaced = false
  const out = lines.map((line) => {
    if (new RegExp(`^\\s*${name}\\s*=`).test(line)) { replaced = true; return `${name}=${value}` }
    return line
  })
  if (!replaced) {
    if (out.length && out[out.length - 1] !== '') out.push('')
    out.push(`${name}=${value}`)
  }
  while (out.length && out[out.length - 1] === '') out.pop()
  writeFileSync(file, `${out.join('\n')}\n`, 'utf8')
  try { chmodSync(file, 0o600) } catch { /* best effort on Windows */ }
  return file
}

export function resolveContext(flags) {
  const root = resolve(flags.root || process.env.EASEL_ROOT || process.cwd())
  const url = String(flags.url || process.env.EASEL_ENGINE_URL || DEFAULT_ENGINE_URL).replace(/\/+$/, '')
  const token = String(process.env[TOKEN_ENV] || readEnvValue(root, TOKEN_ENV) || '').trim()
  return { root, url, token }
}

async function fetchStatus(url, token, timeoutMs = 5000) {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), timeoutMs)
  try {
    const response = await fetch(`${url}/api/agent/status`, {
      headers: { 'X-Easel-Token': token, Accept: 'application/json' },
      signal: controller.signal,
    })
    const text = await response.text()
    let data = null
    try { data = text ? JSON.parse(text) : null } catch { /* raw text */ }
    return { ok: response.ok, status: response.status, data, text }
  } finally {
    clearTimeout(timer)
  }
}

function maskToken(token) {
  if (!token) return '(未配置)'
  if (token.length <= 8) return '***'
  return `${token.slice(0, 4)}…${token.slice(-4)}`
}

function countSkills(dir) {
  try {
    return readdirSync(dir).filter((entry) => existsSync(join(dir, entry, 'SKILL.md'))).length
  } catch {
    return -1
  }
}

async function main(argv = process.argv.slice(2)) {
  const { command, flags } = parseArgs(argv)
  const { root, url, token } = resolveContext(flags)
  if (command === 'help' || command === '--help' || command === '-h') {
    console.log('用法：easel-dsh <install-token|status|doctor|help> [--root <Easel 根目录>] [--url <Engine 地址>]')
    return 0
  }
  if (command === 'install-token') {
    const existing = readEnvValue(root, TOKEN_ENV) || process.env[TOKEN_ENV] || ''
    if (existing && !flags.force) {
      console.log(`已存在 ${TOKEN_ENV}（${maskToken(existing)}）。如需重新生成请加 --force。`)
      return 0
    }
    const value = randomBytes(24).toString('hex')
    const file = upsertEnvVar(root, TOKEN_ENV, value)
    console.log(`已生成 ${TOKEN_ENV} 并写入 ${file}（${maskToken(value)}，已尝试设为 0600）。`)
    console.log('Easel Engine 与 dsh 插件会在下次请求时读取新 token，无需重启。')
    return 0
  }
  if (command === 'status') {
    if (!token) { console.error(`未找到 ${TOKEN_ENV}：请先运行 easel-dsh install-token`); return 1 }
    try {
      const result = await fetchStatus(url, token)
      if (!result.ok) {
        console.error(`Engine 返回 ${result.status}：${(result.data && (result.data.detail || result.data.message)) || result.text || '请求失败'}`)
        return 1
      }
      console.log(JSON.stringify(result.data, null, 2))
      return 0
    } catch (error) {
      console.error(`无法连接 Easel Engine（${url}）：${error?.message || error}`)
      return 1
    }
  }
  if (command === 'doctor') {
    const lines = []
    let failed = false
    const record = (name, ok, detail) => {
      lines.push(`${ok ? '✓' : '✗'} ${name}${detail ? `：${detail}` : ''}`)
      if (!ok) failed = true
    }
    record('token', Boolean(token), token ? maskToken(token) : `未配置 ${TOKEN_ENV}（运行 install-token）`)
    if (token) {
      try {
        const result = await fetchStatus(url, token)
        record('Engine 可访问', result.ok, result.ok ? `${url}（ok=${result.data?.ok}, runtime=${result.data?.runtime ?? '-'}）` : `HTTP ${result.status}`)
      } catch (error) {
        record('Engine 可访问', false, `${url}：${error?.message || error}`)
      }
    } else {
      record('Engine 可访问', false, '缺少 token，跳过')
    }
    const skillsDir = flags.skillsRoot ? resolve(flags.skillsRoot) : join(root, 'skills', 'builtin')
    const skillsCount = countSkills(skillsDir)
    record('技能目录', skillsCount > 0, skillsCount > 0 ? `${skillsDir}（${skillsCount} 个技能）` : `${skillsDir} 未找到 SKILL.md`)
    const bundled = join(PLUGIN_ROOT, 'skills', 'easel', 'SKILL.md')
    record('入口技能', existsSync(bundled), bundled)
    console.log(lines.join('\n'))
    return failed ? 1 : 0
  }
  console.error(`未知命令：${command}（用 help 查看用法）`)
  return 2
}

const isMain = process.argv[1] && pathToFileURL(resolve(process.argv[1])).href === import.meta.url
if (isMain) {
  main().then((code) => { process.exitCode = code }).catch((error) => {
    console.error(error?.message || String(error))
    process.exitCode = 1
  })
}

export { main }
