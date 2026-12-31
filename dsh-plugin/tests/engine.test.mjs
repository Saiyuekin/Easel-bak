import assert from 'node:assert/strict'
import { test } from 'node:test'
import { EngineClient, EngineError } from '../lib/engine.js'

function captureFetch(reply) {
  const calls = []
  const fetchImpl = async (url, options) => {
    calls.push({ url, options })
    return typeof reply === 'function' ? reply(url, options) : reply
  }
  return { calls, fetchImpl }
}

const okResponse = (body) => new Response(JSON.stringify(body), { status: 200, headers: { 'content-type': 'application/json' } })

test('sends token header, query and JSON body', async () => {
  const { calls, fetchImpl } = captureFetch(() => okResponse({ ok: true }))
  const client = new EngineClient({ engineUrl: 'http://127.0.0.1:7860/', getToken: () => 'secret', fetchImpl })
  const data = await client.get('/api/agent/trends', { platforms: 'weibo', limit: 5, empty: '' })
  assert.deepEqual(data, { ok: true })
  const url = new URL(calls[0].url)
  assert.equal(url.pathname, '/api/agent/trends')
  assert.equal(url.searchParams.get('platforms'), 'weibo')
  assert.equal(url.searchParams.get('limit'), '5')
  assert.equal(url.searchParams.has('empty'), false)
  assert.equal(calls[0].options.headers['X-Easel-Token'], 'secret')

  await client.post('/api/agent/ideas', { title: 't' })
  assert.equal(calls[1].options.method, 'POST')
  assert.deepEqual(JSON.parse(calls[1].options.body), { title: 't' })
})

test('missing token fails fast with an actionable error', async () => {
  const { calls, fetchImpl } = captureFetch(okResponse({}))
  const client = new EngineClient({ engineUrl: 'http://127.0.0.1:7860', getToken: () => '', fetchImpl })
  await assert.rejects(() => client.get('/api/agent/status'), (error) => {
    assert.ok(error instanceof EngineError)
    assert.equal(error.code, 'token_missing')
    assert.match(error.message, /EASEL_AGENT_TOKEN/)
    return true
  })
  assert.equal(calls.length, 0)
})

test('maps HTTP failures to readable errors', async () => {
  const unauthorized = new EngineClient({
    getToken: () => 'x',
    fetchImpl: captureFetch(new Response(JSON.stringify({ detail: 'bad token' }), { status: 401 })).fetchImpl,
  })
  await assert.rejects(() => unauthorized.get('/api/agent/status'), (error) => {
    assert.equal(error.code, 'unauthorized')
    assert.equal(error.status, 401)
    assert.match(error.message, /401/)
    assert.match(error.message, /bad token/)
    return true
  })

  const unavailable = new EngineClient({
    getToken: () => 'x',
    fetchImpl: captureFetch(new Response(JSON.stringify({ detail: 'agent API 未启用' }), { status: 503 })).fetchImpl,
  })
  await assert.rejects(() => unavailable.get('/api/agent/status'), (error) => {
    assert.equal(error.code, 'unavailable')
    assert.match(error.message, /agent API 未启用/)
    return true
  })

  const badRequest = new EngineClient({
    getToken: () => 'x',
    fetchImpl: captureFetch(new Response(JSON.stringify({ detail: '未知平台' }), { status: 404 })).fetchImpl,
  })
  await assert.rejects(() => badRequest.get('/api/agent/platforms/nope'), /未知平台/)
})

test('network failures and timeouts are explained', async () => {
  const offline = new EngineClient({
    engineUrl: 'http://127.0.0.1:9',
    getToken: () => 'x',
    fetchImpl: async () => { throw new TypeError('fetch failed') },
  })
  await assert.rejects(() => offline.get('/api/agent/status'), (error) => {
    assert.equal(error.code, 'network')
    assert.match(error.message, /无法连接 Easel Engine/)
    assert.match(error.message, /127\.0\.0\.1:9/)
    return true
  })

  const hanging = new EngineClient({
    timeoutMs: 20,
    getToken: () => 'x',
    fetchImpl: (url, options) => new Promise((_, reject) => {
      options.signal.addEventListener('abort', () => reject(new Error('aborted')))
    }),
  })
  await assert.rejects(() => hanging.get('/api/agent/status'), (error) => {
    assert.equal(error.code, 'timeout')
    assert.match(error.message, /超时/)
    return true
  })
})

test('aborted caller signals propagate instead of becoming timeouts', async () => {
  const controller = new AbortController()
  const client = new EngineClient({
    timeoutMs: 5000,
    getToken: () => 'x',
    fetchImpl: (url, options) => new Promise((_, reject) => {
      options.signal.addEventListener('abort', () => reject(options.signal.reason || new Error('aborted')))
    }),
  })
  const pending = client.get('/api/agent/status', undefined, { signal: controller.signal })
  controller.abort(new Error('user cancelled'))
  await assert.rejects(() => pending, /user cancelled/)
})

test('fetchRaw returns upstream response with token header', async () => {
  const { calls, fetchImpl } = captureFetch(new Response('PNG', { status: 200, headers: { 'content-type': 'image/png' } }))
  const client = new EngineClient({ getToken: () => 't', fetchImpl })
  const response = await client.fetchRaw('/api/media/a/b.png')
  assert.equal(response.status, 200)
  assert.equal(calls[0].options.headers['X-Easel-Token'], 't')
  assert.equal(await response.text(), 'PNG')
})
