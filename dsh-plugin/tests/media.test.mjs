import assert from 'node:assert/strict'
import { test } from 'node:test'
import { MEDIA_ROUTE_PATH, OUTPUT_ROUTE_PATH, mediaPreviewPath, registerMediaRoutes } from '../lib/media.js'

function fakeWebServer() {
  const routes = []
  return { routes, register(route) { routes.push(route); return () => {} } }
}

function fakeUpstreamClient(handler) {
  const calls = []
  return {
    calls,
    async fetchRaw(path) {
      calls.push(path)
      return handler(path)
    },
  }
}

test('mediaPreviewPath encodes each relative segment', () => {
  assert.equal(mediaPreviewPath('老街探店/封面 1.png'), `/plugins/dsh-plugin-easel/media/${encodeURIComponent('老街探店')}/${encodeURIComponent('封面 1.png')}`)
  assert.equal(mediaPreviewPath('a/b/c.mp4'), '/plugins/dsh-plugin-easel/media/a/b/c.mp4')
})

test('registers optional prefix routes and degrades without webServer', () => {
  const logged = []
  const dispose = registerMediaRoutes({ webServer: undefined, client: fakeUpstreamClient(() => new Response()), log: (l, m) => logged.push(`${l}:${m}`) })
  assert.equal(typeof dispose, 'function')
  assert.ok(logged.some((line) => line.includes('跳过 Easel 媒体代理路由')))

  const server = fakeWebServer()
  registerMediaRoutes({ webServer: server, client: fakeUpstreamClient(() => new Response()) })
  assert.equal(server.routes.length, 2)
  assert.deepEqual(server.routes.map((route) => route.path), [MEDIA_ROUTE_PATH, OUTPUT_ROUTE_PATH])
  for (const route of server.routes) {
    assert.equal(route.kind, 'prefix')
    assert.equal(route.auth, 'required')
    assert.equal(typeof route.resource, 'function')
  }
})

test('proxies GET requests with upstream headers and token', async () => {
  const server = fakeWebServer()
  const client = fakeUpstreamClient(() => new Response('PNGDATA', {
    status: 200,
    headers: { 'content-type': 'image/png', 'content-length': '7' },
  }))
  registerMediaRoutes({ webServer: server, client })
  const route = server.routes.find((entry) => entry.path === MEDIA_ROUTE_PATH)
  const response = await route.resource(new Request('http://localhost/plugins/dsh-plugin-easel/media/proj/cover.png?ts=1'))
  assert.equal(response.status, 200)
  assert.equal(response.headers.get('content-type'), 'image/png')
  assert.equal(await response.text(), 'PNGDATA')
  assert.equal(client.calls[0], '/api/media/proj/cover.png?ts=1')
})

test('rejects traversal and 404/503/502 responses cleanly', async () => {
  const server = fakeWebServer()
  const notFound = fakeUpstreamClient(() => new Response('nope', { status: 404 }))
  registerMediaRoutes({ webServer: server, client: notFound })
  const media = server.routes.find((entry) => entry.path === MEDIA_ROUTE_PATH)
  assert.equal((await media.resource(new Request('http://localhost/plugins/dsh-plugin-easel/media/%2e%2e/secret'))).status, 404)
  assert.equal((await media.resource(new Request('http://localhost/plugins/dsh-plugin-easel/media/proj/missing.png'))).status, 404)
  assert.equal(notFound.calls.length, 1)

  const server2 = fakeWebServer()
  const missingToken = fakeUpstreamClient(() => { const error = new Error('no token'); error.code = 'token_missing'; throw error })
  registerMediaRoutes({ webServer: server2, client: missingToken, log: () => {} })
  const media2 = server2.routes.find((entry) => entry.path === MEDIA_ROUTE_PATH)
  assert.equal((await media2.resource(new Request('http://localhost/plugins/dsh-plugin-easel/media/a.png'))).status, 503)

  const server3 = fakeWebServer()
  const failing = fakeUpstreamClient(() => { throw new Error('boom') })
  registerMediaRoutes({ webServer: server3, client: failing, log: () => {} })
  const media3 = server3.routes.find((entry) => entry.path === MEDIA_ROUTE_PATH)
  assert.equal((await media3.resource(new Request('http://localhost/plugins/dsh-plugin-easel/media/a.png'))).status, 502)
})

test('output route proxies to /api/output', async () => {
  const server = fakeWebServer()
  const client = fakeUpstreamClient(() => new Response('{"path":"a.md","content":"hi"}', { status: 200, headers: { 'content-type': 'application/json' } }))
  registerMediaRoutes({ webServer: server, client })
  const output = server.routes.find((entry) => entry.path === OUTPUT_ROUTE_PATH)
  const response = await output.resource(new Request('http://localhost/plugins/dsh-plugin-easel/output/proj/a.md'))
  assert.equal(response.status, 200)
  assert.equal(client.calls[0], '/api/output/proj/a.md')
})
