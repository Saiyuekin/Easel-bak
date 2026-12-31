/** Shared helpers for raw ToolDefinition construction and result rendering. */

export function schemaObject(properties = {}, required = []) {
  return { type: 'object', properties, required, additionalProperties: false }
}

export function textProp(description, extra = {}) {
  return { type: 'string', description, ...extra }
}

export function boolProp(description, extra = {}) {
  return { type: 'boolean', description, ...extra }
}

export function numberProp(description, extra = {}) {
  return { type: 'number', description, ...extra }
}

export function objectProp(description, extra = {}) {
  return { type: 'object', description, additionalProperties: true, ...extra }
}

export function arrayProp(description, items = { type: 'string' }, extra = {}) {
  return { type: 'array', description, items, ...extra }
}

export function truncate(text, limit = 16000) {
  const value = String(text ?? '')
  if (value.length <= limit) return value
  return `${value.slice(0, limit)}\n…（输出过长已截断，共 ${value.length} 字符）`
}

export function renderJson(value) {
  let text
  try { text = JSON.stringify(value, null, 2) } catch { text = String(value) }
  return truncate(text)
}

function asObject(value) {
  if (value === undefined || value === null) return {}
  if (Array.isArray(value)) return { items: value }
  if (typeof value === 'object') return value
  return { value }
}

/**
 * Build a raw dsh ToolDefinition.
 *
 * @param {object} spec
 * @param {string} spec.name
 * @param {string} [spec.title]
 * @param {string} spec.description
 * @param {'read'|'edit'|'delete'|'move'|'search'|'execute'|'fetch'|'other'} [spec.cardKind]
 * @param {{properties?: object, required?: string[]}} [spec.parameters]
 * @param {(args: object, exec?: object) => Promise<unknown>} spec.call
 * @param {(args: object, value: object) => object} [spec.renderResult]
 */
export function makeTool({ name, title, description, cardKind = 'other', parameters, call, renderResult, timeoutMs }) {
  const parametersSchema = schemaObject(parameters?.properties || {}, parameters?.required || [])
  return {
    name,
    description,
    parameters: parametersSchema,
    ...(timeoutMs ? { timeoutMs } : {}),
    output: {
      schema: { type: 'object' },
      render: (_args, value) => {
        const custom = renderResult ? renderResult(_args || {}, value) : undefined
        return [{ type: 'text', text: truncate(custom ?? renderJson(value)) }]
      },
    },
    presentCall: (args) => ({ card: 'generic', title: title || name, kind: cardKind, rawInput: args || {} }),
    async execute(args, exec) {
      const value = await call(args || {}, exec)
      return asObject(value)
    },
  }
}

/** Strip undefined keys (keeps false / 0 / '' for explicit overrides). */
export function pruneUndefined(patch) {
  const out = {}
  for (const [key, value] of Object.entries(patch || {})) {
    if (value !== undefined) out[key] = value
  }
  return out
}
