/** Optional media/output proxy routes under the dsh web server (auth: required). */

export const MEDIA_ROUTE_PATH = '/plugins/dsh-plugin-easel/media'
export const OUTPUT_ROUTE_PATH = '/plugins/dsh-plugin-easel/output'

function notFound() {
  return new Response('not found', { status: 404 })
}

/** Build a same-origin preview path for a file relative to Easel outputs/. */
export function mediaPreviewPath(relPath) {
  const encoded = String(relPath || '').split('/').map(encodeURIComponent).join('/')
  return `${MEDIA_ROUTE_PATH}/${encoded}`
}

function proxyResource(client, routePath, upstreamPrefix, log) {
  return async (request) => {
    let rest = ''
    try {
      const url = new URL(request.url)
      rest = url.pathname.startsWith(routePath) ? url.pathname.slice(routePath.length) : ''
      if (rest.startsWith('/')) rest = rest.slice(1)
      let decoded = ''
      try { decoded = decodeURIComponent(rest) } catch { return notFound() }
      if (!decoded || decoded.startsWith('/') || decoded.split('/').includes('..')) return notFound()
      const upstream = await client.fetchRaw(`${upstreamPrefix}/${rest}${url.search}`, { signal: request.signal })
      if (upstream.status === 404) return notFound()
      const headers = new Headers()
      for (const name of ['content-type', 'content-length', 'content-range', 'accept-ranges', 'etag',
        'last-modified', 'cache-control', 'content-disposition']) {
        const value = upstream.headers.get(name)
        if (value) headers.set(name, value)
      }
      const body = request.method === 'HEAD' ? null : upstream.body
      return new Response(body, { status: upstream.status, headers })
    } catch (error) {
      if (error?.code === 'token_missing') {
        return new Response('Easel Engine token 未配置（X-Easel-Token）', { status: 503 })
      }
      log('warn', `媒体代理失败：${error?.message || error}`)
      return new Response('Easel media proxy unavailable', { status: 502 })
    }
  }
}

/**
 * Register optional exact/prefix routes on the dsh web server.
 * Returns a disposer; missing webServer is fine (tools/skills still work).
 */
export function registerMediaRoutes({ webServer, client, log = () => {} } = {}) {
  if (!webServer || typeof webServer.register !== 'function') {
    log('info', 'webServer 服务不可用：跳过 Easel 媒体代理路由')
    return () => {}
  }
  const disposers = []
  const routes = [
    { kind: 'prefix', path: MEDIA_ROUTE_PATH, auth: 'required',
      resource: proxyResource(client, MEDIA_ROUTE_PATH, '/api/media', log) },
    { kind: 'prefix', path: OUTPUT_ROUTE_PATH, auth: 'required',
      resource: proxyResource(client, OUTPUT_ROUTE_PATH, '/api/output', log) },
  ]
  for (const route of routes) {
    try {
      disposers.push(webServer.register(route))
    } catch (error) {
      log('warn', `注册媒体代理路由 ${route.path} 失败：${error?.message || error}`)
    }
  }
  return () => {
    for (const dispose of disposers) {
      try { typeof dispose === 'function' && dispose() } catch { /* best effort */ }
    }
  }
}
