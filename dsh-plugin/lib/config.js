/** Plugin config: defaults, env/.env token lookup, normalization and optional schema. */
import { readFileSync } from 'node:fs'
import { homedir } from 'node:os'
import { join, resolve } from 'node:path'

export const DEFAULTS = {
  engineUrl: 'http://127.0.0.1:7860',
  easelRoot: '',
  skillsRoot: '',
  timeoutMs: 30000,
}

/** Read EASEL_AGENT_TOKEN from <root>/.env (no expansion; first match wins). */
export function readDotEnvToken(root) {
  const base = String(root || '').trim()
  if (!base) return ''
  try {
    const text = readFileSync(join(resolve(base), '.env'), 'utf8')
    for (const line of text.split(/\r?\n/)) {
      const match = line.trim().match(/^EASEL_AGENT_TOKEN\s*=\s*(.*)$/)
      if (match) return match[1].trim().replace(/^['"]|['"]$/g, '').trim()
    }
  } catch {
    /* .env may not exist yet — token can still come from config or env vars. */
  }
  return ''
}

export function normalizeConfig(raw) {
  const input = raw && typeof raw === 'object' ? raw : {}
  const engineUrl = String(input.engineUrl || process.env.EASEL_ENGINE_URL || DEFAULTS.engineUrl)
    .trim().replace(/\/+$/, '')
  const easelRoot = String(input.easelRoot || process.env.EASEL_ROOT || '').trim()
  const skillsRoot = String(input.skillsRoot || '').trim()
  const timeoutMsRaw = Number(input.timeoutMs)
  const timeoutMs = Number.isFinite(timeoutMsRaw) && timeoutMsRaw > 0 ? timeoutMsRaw : DEFAULTS.timeoutMs
  const token = String(input.token || '').trim()
  return { engineUrl, easelRoot, skillsRoot, timeoutMs, token }
}

/**
 * Resolve the agent token at call time: explicit config → process env → <easelRoot>/.env.
 * A fresh read each call lets `easel-dsh install-token` take effect without restarting dsh.
 */
export function resolveToken(config) {
  if (config.token) return config.token
  if (process.env.EASEL_AGENT_TOKEN) return String(process.env.EASEL_AGENT_TOKEN).trim()
  const roots = [config.easelRoot, process.env.EASEL_ROOT, process.cwd()]
  for (const root of roots) {
    const token = readDotEnvToken(root)
    if (token) return token
  }
  return ''
}

export function resolveSkillsRoot(config) {
  if (config.skillsRoot) return resolve(config.skillsRoot)
  const root = config.easelRoot || process.env.EASEL_ROOT || ''
  if (root) return join(resolve(root), 'skills', 'builtin')
  return join(process.cwd(), 'skills', 'builtin')
}

export function resolveEaselRoot(config) {
  return config.easelRoot || process.env.EASEL_ROOT || process.cwd() || homedir()
}

/** Build the optional Schemastery Config schema; undefined when the package is unavailable. */
export async function loadConfigSchema() {
  try {
    const mod = await import('@deepseek-ai/schemastery')
    const Schema = mod.default ?? mod
    if (!Schema || typeof Schema.object !== 'function') return undefined
    return Schema.object({
      engineUrl: Schema.string().default(DEFAULTS.engineUrl).description('Easel Engine 地址（默认 http://127.0.0.1:7860）'),
      easelRoot: Schema.string().default('').description('Easel 项目根目录（默认读取 EASEL_ROOT 或当前目录）'),
      skillsRoot: Schema.string().default('').description('Easel 技能目录（默认 <Easel 根>/skills/builtin）'),
      timeoutMs: Schema.number().default(DEFAULTS.timeoutMs).description('请求超时（毫秒）'),
      token: Schema.string().role('secret').description('Engine agent token（默认读取 EASEL_AGENT_TOKEN 或 <Easel 根>/.env）'),
    })
  } catch {
    return undefined
  }
}
