import assert from 'node:assert/strict'
import { existsSync, mkdtempSync, mkdirSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { BUNDLED_ENTRY_DIR, createSkillProvider, parseFrontmatter } from '../lib/skill-provider.js'
import { REPO_ROOT } from './helpers.mjs'

test('parseFrontmatter handles single-line, folded and quoted values', () => {
  const fm = parseFrontmatter([
    '---',
    'name: demo-skill',
    "description: '单行描述'",
    'extra: ignored',
    'whenToUse: >-',
    '  第一行',
    '  第二行',
    '---',
    '# Body',
  ].join('\n'))
  assert.equal(fm.name, 'demo-skill')
  assert.equal(fm.description, '单行描述')
  assert.equal(fm.whenToUse, '第一行 第二行')
  assert.equal(fm.extra, undefined)
})

test('provider lists Easel builtin skills plus the bundled entry skill', async () => {
  const provider = createSkillProvider({ skillsRoot: join(REPO_ROOT, 'skills', 'builtin') })
  assert.equal(provider.name, 'easel')
  const candidates = await provider.list()
  const byName = new Map(candidates.map((candidate) => [candidate.name, candidate]))
  assert.ok(byName.has('easel'), 'entry skill easel missing')
  assert.ok(candidates.length >= 100, `expected many builtin skills, got ${candidates.length}`)
  for (const candidate of candidates) {
    assert.match(candidate.name, /^[a-z0-9][a-z0-9-]*$/)
    assert.ok(candidate.description.length > 0, `${candidate.name} missing description`)
    assert.deepEqual(candidate.invocation, { modelInvocable: true, userInvocable: true })
    assert.equal(candidate.provider, 'easel')
    assert.equal(candidate.source, 'bundled')
    assert.equal(candidate.rank, 600)
    assert.equal(candidate.resourceBase.kind, 'directory')
    assert.ok(existsSync(candidate.locator), `${candidate.name} locator missing`)
  }
})

test('provider get returns full content for entry skill and builtin skills', async () => {
  const provider = createSkillProvider({ skillsRoot: join(REPO_ROOT, 'skills', 'builtin') })
  const candidates = await provider.list()
  const entry = candidates.find((candidate) => candidate.name === 'easel')
  const entryDoc = await provider.get(entry)
  assert.match(entryDoc.content, /Easel 内容运营/)
  assert.equal(entryDoc.name, 'easel')

  const builtin = candidates.find((candidate) => candidate.name !== 'easel')
  const doc = await provider.get(builtin)
  assert.ok(doc && doc.content && doc.content.length > 50, 'builtin skill content missing')
})

test('provider reads a custom root and skips invalid skills', async () => {
  const root = mkdtempSync(join(tmpdir(), 'easel-skills-'))
  const good = join(root, 'custom-one')
  mkdirSync(good)
  writeFileSync(join(good, 'SKILL.md'), '---\nname: custom-one\ndescription: 自定义技能\n---\n# Custom\n')
  const bad = join(root, 'bad-name')
  mkdirSync(bad)
  writeFileSync(join(bad, 'SKILL.md'), '---\nname: Bad Name\ndescription: 无效\n---\n')
  const noDesc = join(root, 'no-desc')
  mkdirSync(noDesc)
  writeFileSync(join(noDesc, 'SKILL.md'), '---\nname: no-desc\n---\n')
  const provider = createSkillProvider({ skillsRoot: root })
  const names = (await provider.list()).map((candidate) => candidate.name)
  assert.ok(names.includes('custom-one'))
  assert.ok(!names.includes('Bad Name'))
  assert.ok(!names.includes('no-desc'))
  assert.ok(names.includes('easel'))
})

test('bundled entry skill directory exists', () => {
  assert.ok(existsSync(join(BUNDLED_ENTRY_DIR, 'SKILL.md')))
  assert.ok(existsSync(join(BUNDLED_ENTRY_DIR, 'references', 'connection.md')))
  assert.ok(existsSync(join(BUNDLED_ENTRY_DIR, 'references', 'tools.md')))
  assert.ok(existsSync(join(BUNDLED_ENTRY_DIR, 'references', 'workflows.md')))
  assert.ok(existsSync(join(BUNDLED_ENTRY_DIR, 'references', 'publishing.md')))
})
