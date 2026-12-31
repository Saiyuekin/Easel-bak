import assert from 'node:assert/strict'
import { test } from 'node:test'
import * as plugin from '../lib/index.js'
import { createTools } from '../lib/tools/index.js'
import { fakeCtx, REPO_ROOT } from './helpers.mjs'

test('plugin exports the expected Cordis shape', () => {
  assert.equal(plugin.name, 'dsh-plugin-easel')
  assert.deepEqual(plugin.inject, ['tools', 'skills'])
  assert.equal(typeof plugin.apply, 'function')
  assert.ok(plugin.RISK_ASK instanceof Set)
})

test('apply registers the full tool surface, approval gate, skills and media routes', async () => {
  const ctx = fakeCtx()
  plugin.apply(ctx, { engineUrl: 'http://127.0.0.1:7999', easelRoot: REPO_ROOT, timeoutMs: 5000 })

  const expected = createTools({ get() {}, post() {}, put() {}, delete() {} }, { config: {} }).length
  assert.equal(ctx._tools.size, expected)
  assert.equal(expected, 45)
  assert.ok(ctx._tools.has('easel_status'))
  assert.ok(ctx._tools.has('publish_submit'))

  const gate = ctx._events.get('tools/pre-execute')
  assert.equal(typeof gate, 'function')
  const decision = await gate({ name: 'publish_submit' }, async () => ({ kind: 'allow' }))
  assert.equal(decision.kind, 'ask')
  const passthrough = await gate({ name: 'list_channels' }, async () => ({ kind: 'allow' }))
  assert.equal(passthrough.kind, 'allow')

  assert.equal(ctx._providers.length, 1)
  const provider = ctx._providers[0]
  assert.equal(provider.name, 'easel')
  const candidates = await provider.list()
  assert.ok(candidates.some((candidate) => candidate.name === 'easel'))
  assert.ok(candidates.length >= 100)

  assert.equal(ctx._routes.length, 2)
  assert.equal(ctx._routes[0].auth, 'required')
})

test('apply degrades cleanly without a webServer service', () => {
  const ctx = fakeCtx({ withWebServer: false })
  plugin.apply(ctx, { engineUrl: 'http://127.0.0.1:7999', easelRoot: REPO_ROOT })
  assert.equal(ctx._tools.size, 45)
  assert.equal(ctx._routes.length, 0)
  assert.equal(ctx._providers.length, 1)
})

test('apply tolerates individual tool registration failures', () => {
  const ctx = fakeCtx()
  const original = ctx.tools.register
  let rejected = 0
  ctx.tools.register = (definition) => {
    if (definition.name === 'env_install' && rejected === 0) {
      rejected += 1
      throw new Error('simulated registration failure')
    }
    return original(definition)
  }
  plugin.apply(ctx, { engineUrl: 'http://127.0.0.1:7999', easelRoot: REPO_ROOT })
  assert.equal(ctx._tools.size, 44)
  assert.ok(!ctx._tools.has('env_install'))
})

test('tool execute goes through the injected EngineClient with the configured URL', async () => {
  const originalFetch = globalThis.fetch
  const calls = []
  globalThis.fetch = async (url, options) => {
    calls.push({ url, options })
    return new Response(JSON.stringify({ ok: true, runtime: 'deepseek' }), { status: 200 })
  }
  try {
    const ctx = fakeCtx()
    plugin.apply(ctx, { engineUrl: 'http://127.0.0.1:7999', easelRoot: REPO_ROOT, token: 'tok' })
    const tool = ctx._tools.get('easel_status')
    const value = await tool.execute({}, { signal: new AbortController().signal })
    assert.deepEqual(value, { ok: true, runtime: 'deepseek' })
    assert.equal(calls[0].url, 'http://127.0.0.1:7999/api/agent/status')
    assert.equal(calls[0].options.headers['X-Easel-Token'], 'tok')
  } finally {
    globalThis.fetch = originalFetch
  }
})
