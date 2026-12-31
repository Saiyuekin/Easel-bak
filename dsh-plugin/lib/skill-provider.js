/** Skill provider: exposes Easel's skills/builtin (118 skills) + the bundled entry skill. */
import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const PROVIDER_NAME = 'easel'
const BUNDLED_SKILLS_ROOT = join(dirname(fileURLToPath(import.meta.url)), '..', 'skills')
const BUNDLED_ENTRY_DIR = join(BUNDLED_SKILLS_ROOT, 'easel')
const SKILL_NAME_RE = /^[a-z0-9][a-z0-9-]*$/

const CANDIDATE_KEYS = new Set(['name', 'description', 'whenToUse', 'metadata', 'disable-model-invocation', 'user-invocable'])

/** Parse the YAML frontmatter subset used by SKILL.md files (single lines + folded/literal blocks). */
export function parseFrontmatter(raw) {
  const match = String(raw || '').match(/^---\r?\n([\s\S]*?)\r?\n---/)
  if (!match) return {}
  const out = {}
  let current = null
  for (const line of match[1].split(/\r?\n/)) {
    const kv = line.match(/^([A-Za-z0-9_-]+):[ \t]*(.*)$/)
    if (kv) {
      current = kv[1]
      if (!CANDIDATE_KEYS.has(current)) { current = null; continue }
      const value = kv[2].trim()
      out[current] = /^[>|][+-]?[0-9]*$/.test(value) ? '' : value.replace(/^['"]|['"]$/g, '')
    } else if (current && /^[ \t]+\S/.test(line)) {
      const piece = line.trim()
      out[current] = out[current] ? `${out[current]} ${piece}` : piece
    }
  }
  return out
}

function toCandidate(dir, entry, skillFile) {
  let raw = ''
  try { raw = readFileSync(skillFile, 'utf8') } catch { return null }
  const fm = parseFrontmatter(raw)
  const name = String(fm.name || entry).trim()
  if (!SKILL_NAME_RE.test(name)) return null
  const description = String(fm.description || '').trim()
  if (!description) return null
  return {
    name,
    description,
    invocation: { modelInvocable: true, userInvocable: true },
    provider: PROVIDER_NAME,
    source: 'bundled',
    resourceBase: { kind: 'directory', path: join(dir, entry) },
    rank: 600,
    locator: skillFile,
    ...(fm.whenToUse ? { whenToUse: String(fm.whenToUse) } : {}),
  }
}

function scanDir(directory) {
  const list = []
  let entries = []
  try { entries = readdirSync(directory).sort() } catch { return list }
  for (const entry of entries) {
    const skillFile = join(directory, entry, 'SKILL.md')
    if (!existsSync(skillFile)) continue
    const candidate = toCandidate(directory, entry, skillFile)
    if (candidate) list.push(candidate)
  }
  return list
}

/**
 * Create a dsh SkillProvider for ctx.skills.registerProvider(() => provider).
 * Discovery runs fresh on each list() call so newly added skills appear next step.
 */
export function createSkillProvider({ skillsRoot, log = () => {} } = {}) {
  const provider = {
    name: PROVIDER_NAME,
    async list() {
      const byName = new Map()
      if (skillsRoot && existsSync(skillsRoot)) {
        for (const candidate of scanDir(skillsRoot)) byName.set(candidate.name, candidate)
      }
      for (const candidate of scanDir(BUNDLED_SKILLS_ROOT)) byName.set(candidate.name, candidate)
      return [...byName.values()]
    },
    async get(candidate) {
      if (!candidate || typeof candidate.name !== 'string') return undefined
      const locator = candidate.locator || join(BUNDLED_ENTRY_DIR, 'SKILL.md')
      let raw = ''
      try { raw = readFileSync(locator, 'utf8') } catch { return undefined }
      const fm = parseFrontmatter(raw)
      return {
        name: candidate.name,
        description: fm.description || candidate.description || '',
        invocation: { modelInvocable: true, userInvocable: true },
        provider: PROVIDER_NAME,
        source: 'bundled',
        resourceBase: candidate.resourceBase || { kind: 'directory', path: dirname(locator) },
        content: raw,
      }
    },
  }
  return provider
}

export { PROVIDER_NAME, BUNDLED_ENTRY_DIR }
