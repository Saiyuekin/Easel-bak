/** Minimal HTTP client for the Easel Engine agent API (/api/agent/*). */

export class EngineError extends Error {
  constructor(message, { status, code } = {}) {
    super(message)
    this.name = 'EngineError'
    if (status !== undefined) this.status = status
    if (code !== undefined) this.code = code
  }
}

const TOKEN_MISSING = 'Easel Engine token 未配置：请运行 easel-dsh install-token 生成并写入 .env 的 EASEL_AGENT_TOKEN，或在插件配置里填写 token'

function detailOf(data, fallback) {
  if (data && typeof data === 'object') {
    const detail = data.detail ?? data.message ?? data.error
    if (typeof detail === 'string' && detail.trim()) return detail
    if (detail !== undefined) return JSON.stringify(detail)
  }
  return fallback
}

export class EngineClient {
  constructor({ engineUrl, getToken, timeoutMs = 30000, fetchImpl } = {}) {
    this.engineUrl = String(engineUrl || 'http://127.0.0.1:7860').replace(/\/+$/, '')
    this.getToken = typeof getToken === 'function' ? getToken : () => ''
    this.timeoutMs = timeoutMs
    this.fetch = fetchImpl || globalThis.fetch.bind(globalThis)
  }

  async _send(method, path, { query, body, signal } = {}) {
    const token = String(this.getToken() || '').trim()
    if (!token) throw new EngineError(TOKEN_MISSING, { code: 'token_missing' })
    const url = new URL(`${this.engineUrl}${path}`)
    if (query) {
      for (const [key, value] of Object.entries(query)) {
        if (value !== undefined && value !== null && value !== '') url.searchParams.set(key, String(value))
      }
    }
    const controller = new AbortController()
    let timedOut = false
    const timer = setTimeout(() => { timedOut = true; controller.abort() }, this.timeoutMs)
    const onAbort = () => controller.abort(signal.reason)
    if (signal) {
      if (signal.aborted) controller.abort(signal.reason)
      else signal.addEventListener('abort', onAbort, { once: true })
    }
    try {
      const response = await this.fetch(url.toString(), {
        method,
        headers: {
          'Content-Type': 'application/json',
          Accept: 'application/json',
          'X-Easel-Token': token,
        },
        body: body === undefined ? undefined : JSON.stringify(body),
        signal: controller.signal,
      })
      const text = await response.text()
      let data = null
      try { data = text ? JSON.parse(text) : null } catch { /* keep raw text */ }
      if (!response.ok) {
        const detail = detailOf(data, text || response.statusText)
        if (response.status === 401) {
          throw new EngineError(`Easel Engine 拒绝了 token（401）：${detail}`, { status: 401, code: 'unauthorized' })
        }
        if (response.status === 503) {
          throw new EngineError(String(detail), { status: 503, code: 'unavailable' })
        }
        throw new EngineError(`Easel Engine 返回错误（${response.status}）：${detail}`, { status: response.status, code: 'http' })
      }
      return data
    } catch (error) {
      if (error instanceof EngineError) throw error
      if (signal?.aborted) throw error
      if (timedOut) {
        throw new EngineError(`Easel Engine 请求超时（${this.timeoutMs}ms）：${method} ${path}`, { code: 'timeout' })
      }
      const reason = error && error.message ? ` ${error.message}` : ''
      throw new EngineError(
        `无法连接 Easel Engine（${this.engineUrl}）：请确认 Easel Web 已启动（easel web），且 engineUrl 配置正确。${reason}`,
        { code: 'network' },
      )
    } finally {
      clearTimeout(timer)
      if (signal) signal.removeEventListener?.('abort', onAbort)
    }
  }

  get(path, query, opts) { return this._send('GET', path, { ...opts, query }) }
  post(path, body, opts) { return this._send('POST', path, { ...opts, body: body ?? {} }) }
  put(path, body, opts) { return this._send('PUT', path, { ...opts, body: body ?? {} }) }
  delete(path, query, opts) { return this._send('DELETE', path, { ...opts, query }) }

  /** Raw fetch for streaming media proxies (returns the upstream Response untouched). */
  async fetchRaw(path, { signal } = {}) {
    const token = String(this.getToken() || '').trim()
    if (!token) throw new EngineError(TOKEN_MISSING, { code: 'token_missing' })
    const url = new URL(`${this.engineUrl}${path}`)
    return this.fetch(url.toString(), { method: 'GET', headers: { 'X-Easel-Token': token }, signal })
  }
}
