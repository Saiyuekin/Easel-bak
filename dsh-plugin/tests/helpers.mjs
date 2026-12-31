// Shared test helpers for dsh-plugin-easel (not a *.test.mjs file).
import { fileURLToPath } from 'node:url'
import { dirname, resolve } from 'node:path'

export const PLUGIN_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..')
export const REPO_ROOT = resolve(PLUGIN_ROOT, '..')

/** Build a fake Cordis context capturing tool/skill/listener/route registrations. */
export function fakeCtx({ withWebServer = true } = {}) {
  const tools = new Map()
  const events = new Map()
  const providers = []
  const routes = []
  const disposers = []
  const ctx = {
    tools: {
      register(definition) {
        if (tools.has(definition.name)) throw new Error(`duplicate tool ${definition.name}`)
        tools.set(definition.name, definition)
        return () => tools.delete(definition.name)
      },
    },
    skills: {
      registerProvider(factory) {
        providers.push(typeof factory === 'function' ? factory() : factory)
        return () => {}
      },
    },
    on(event, handler) {
      events.set(event, handler)
      return () => events.delete(event)
    },
    get(name) {
      if (name !== 'webServer') return undefined
      if (!withWebServer) return undefined
      return {
        register(route) {
          routes.push(route)
          return () => {}
        },
      }
    },
    logger: { info() {}, warn() {}, error() {} },
    effect(fn) {
      const disposer = fn()
      if (typeof disposer === 'function') disposers.push(disposer)
      return () => {}
    },
  }
  return Object.assign(ctx, { _tools: tools, _events: events, _providers: providers, _routes: routes, _disposers: disposers })
}

/** Build a fake EngineClient recording calls; `handler` maps "METHOD path" → reply (value or Error). */
export function fakeClient(handler) {
  const calls = []
  const reply = (record) => {
    if (typeof handler === 'function') return handler(record)
    return handler ? handler[`${record.method} ${record.path}`] : undefined
  }
  const call = (method) => async (path, arg) => {
    const record = { method, path }
    if (method === 'GET' || method === 'DELETE') record.query = arg
    else record.body = arg
    calls.push(record)
    const value = reply(record)
    if (value instanceof Error) throw value
    return value
  }
  return {
    calls,
    get: call('GET'),
    post: call('POST'),
    put: call('PUT'),
    delete: call('DELETE'),
    async fetchRaw(path) {
      const record = { method: 'RAW', path }
      calls.push(record)
      const value = reply(record)
      if (value instanceof Error) throw value
      return value
    },
  }
}
