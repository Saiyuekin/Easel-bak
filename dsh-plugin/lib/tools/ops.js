/** 系统工具：连接状态/帮助、环境工具体检与安装（需审批）。 */
import { boolProp, makeTool, textProp } from '../utils.js'

const enc = (value) => encodeURIComponent(String(value))

export function createOpsTools(client, options = {}) {
  const sig = (exec) => ({ signal: exec?.signal })
  const config = options.config || {}
  return [
    makeTool({
      name: 'easel_status',
      title: '查看 Easel 连接状态',
      cardKind: 'read',
      description: '查看 Easel Engine 连接与运行状态：运行引擎、网关、技能数、画像数、产物数、频道登录数。工具返回连接错误时先用它排查。',
      parameters: { properties: {} },
      call: (_args, exec) => client.get('/api/agent/status', undefined, sig(exec)),
    }),
    makeTool({
      name: 'easel_connection_help',
      title: 'Easel 连接帮助',
      cardKind: 'read',
      description: '返回 Easel 连接排障指引（Engine 是否启动、token 配置、插件配置、常见错误 401/503/连接失败的处理）。',
      parameters: { properties: {} },
      call: async () => ({
        engineUrl: config.engineUrl || 'http://127.0.0.1:7860',
        easelRoot: config.easelRoot || process.env.EASEL_ROOT || '',
        steps: [
          '1. 启动 Easel Web（Engine）：在 Easel 项目根目录运行 `easel web --port 7860`（或你实际使用的端口）。',
          '2. 生成/同步 agent token：在 Easel 项目根目录运行 `node dsh-plugin/scripts/easel-dsh.mjs install-token`（写入 .env 的 EASEL_AGENT_TOKEN；也支持环境变量 EASEL_AGENT_TOKEN）。',
          '3. 确认 dsh 插件配置的 engineUrl 与 Engine 端口一致（默认 http://127.0.0.1:7860）。',
          '4. 运行 `node dsh-plugin/scripts/easel-dsh.mjs doctor` 做体检（token、Engine、技能目录）。',
          '常见错误：401 → token 不一致；503 → Engine 未配置 EASEL_AGENT_TOKEN；连接失败 → Engine 未启动或端口不对；无技能 → EASEL_ROOT / skillsRoot 指向错误。',
        ],
        notes: [
          'Easel 插件只通过公开的 dsh 插件契约注册工具/技能/审批门禁，可随 dsh 官方版本升级。',
          '“发布”类操作（publish_submit 等）会强制请求用户审批；失败或结果不明时不要自动重试。',
        ],
      }),
    }),
    makeTool({
      name: 'env_status',
      title: '环境工具体检',
      cardKind: 'read',
      description: '体检本机环境工具（Node、ffmpeg、Python、Playwright Chromium、biliup、Remotion 等）的安装状态。',
      parameters: { properties: { refresh: boolProp('是否强制重新检测（忽略缓存）') } },
      call: ({ refresh }, exec) => client.get('/api/agent/env/tools', { refresh }, sig(exec)),
    }),
    makeTool({
      name: 'env_install',
      title: '安装环境工具',
      cardKind: 'execute',
      description: '在本机后台安装/重装一个环境工具（会下载并运行安装程序，属于敏感操作，会请求用户审批）。返回 jobId，用 env_job_status 轮询进度。',
      parameters: {
        properties: { id: textProp('工具 id（先用 env_status 查看可用 id）') },
        required: ['id'],
      },
      call: ({ id }, exec) => client.post('/api/agent/env/install', { id }, sig(exec)),
    }),
    makeTool({
      name: 'env_job_status',
      title: '查询环境安装进度',
      cardKind: 'read',
      description: '查询环境工具安装任务的进度与结果（running / ok / fail + 日志行）。',
      parameters: {
        properties: { jobId: textProp('安装任务 jobId') },
        required: ['jobId'],
      },
      call: ({ jobId }, exec) => client.get(`/api/agent/env/job/${enc(jobId)}`, undefined, sig(exec)),
    }),
  ]
}
