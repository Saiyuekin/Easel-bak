/**
 * dsh-plugin-easel — Easel 内容运营工作台插件（DeepSeek Harness out-of-tree bundle）。
 *
 * 运行时不 import 任何 dsh 包；只用公开 Cordis 服务契约：
 *   ctx.tools.register / ctx.skills.registerProvider / ctx.on('tools/pre-execute') /
 *   ctx.get('webServer')?.register / ctx.logger / ctx.effect
 * 因此可随 dsh 官方版本升级（engines.dsh 约束兼容范围）。
 */
import { loadConfigSchema, normalizeConfig, resolveSkillsRoot, resolveToken } from './config.js'
import { EngineClient } from './engine.js'
import { createTools } from './tools/index.js'
import { createSkillProvider } from './skill-provider.js'
import { preExecuteGate, RISK_ASK, ASK_MESSAGES } from './approval.js'
import { registerMediaRoutes, MEDIA_ROUTE_PATH, OUTPUT_ROUTE_PATH, mediaPreviewPath } from './media.js'

export const name = 'dsh-plugin-easel'
export const inject = ['tools', 'skills']

/** 可选 Schemastery Config schema；包不可用时为 undefined（降级为 YAML 配置，不影响工具/技能）。 */
export let Config
try {
  Config = await loadConfigSchema()
} catch {
  Config = undefined
}

export function apply(ctx, rawConfig = {}) {
  const config = normalizeConfig(rawConfig)
  const logger = ctx.logger || {}
  const log = (level, message) => {
    const fn = logger[level]
    if (typeof fn === 'function') fn.call(logger, `[easel] ${message}`)
  }

  const client = new EngineClient({
    engineUrl: config.engineUrl,
    timeoutMs: config.timeoutMs,
    getToken: () => resolveToken(config),
  })

  // 1) 注册全量领域工具（host 行注册进全局层 → 所有 preset / IM / schedule 会话可见）
  const tools = createTools(client, { config })
  const registered = []
  for (const tool of tools) {
    try {
      ctx.tools.register(tool)
      registered.push(tool.name)
    } catch (error) {
      log('warn', `注册工具 ${tool.name} 失败：${error?.message || error}`)
    }
  }

  // 2) 审批门禁：敏感工具在 tools/pre-execute 阶段返回 ask，走 dsh 原生审批 UI
  try {
    ctx.on('tools/pre-execute', preExecuteGate)
  } catch (error) {
    log('warn', `注册审批门禁失败：${error?.message || error}`)
  }

  // 3) 技能提供方：Easel skills/builtin（118 个）+ 插件内入口技能 easel
  try {
    const provider = createSkillProvider({ skillsRoot: resolveSkillsRoot(config), log })
    ctx.skills.registerProvider(() => provider)
  } catch (error) {
    log('warn', `注册 Easel 技能提供方失败：${error?.message || error}`)
  }

  // 4) 可选媒体/产物代理路由（缺 webServer 时自动跳过）
  let disposeMedia = () => {}
  try {
    const webServer = typeof ctx.get === 'function' ? ctx.get('webServer') : undefined
    disposeMedia = registerMediaRoutes({ webServer, client, log })
  } catch (error) {
    log('warn', `注册媒体代理路由失败：${error?.message || error}`)
  }
  if (typeof ctx.effect === 'function') {
    ctx.effect(() => () => {
      try { disposeMedia() } catch { /* best effort */ }
    }, 'dsh-plugin-easel.media')
  }

  log('info', `已注册 ${registered.length} 个工具、Easel 技能提供方与审批门禁（Engine: ${config.engineUrl}）`)
  if (!resolveToken(config)) {
    log('warn', '未找到 EASEL_AGENT_TOKEN：请运行 `node dsh-plugin/scripts/easel-dsh.mjs install-token` 生成并写入 Easel 根目录 .env，或在插件配置里填写 token')
  }
}

export {
  RISK_ASK,
  ASK_MESSAGES,
  MEDIA_ROUTE_PATH,
  OUTPUT_ROUTE_PATH,
  mediaPreviewPath,
}
