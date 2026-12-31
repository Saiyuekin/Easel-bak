/** 创作数据工具：支持平台列表与数据抓取。 */
import { makeTool, textProp } from '../utils.js'

const enc = (value) => encodeURIComponent(String(value))

export function createAnalyticsTools(client) {
  const sig = (exec) => ({ signal: exec?.signal })
  return [
    makeTool({
      name: 'analytics_platforms',
      title: '列出可取数的平台',
      cardKind: 'read',
      description: '列出支持创作数据抓取的平台及登录状态。',
      parameters: { properties: {} },
      call: (_args, exec) => client.get('/api/agent/analytics/platforms', undefined, sig(exec)),
    }),
    makeTool({
      name: 'fetch_analytics',
      title: '抓取账号创作数据',
      cardKind: 'fetch',
      description: '抓取某平台已登录账号的创作数据（粉丝/获赞/作品等，可能启动浏览器并有缓存/耗时）。',
      parameters: {
        properties: { platform: textProp('平台 id，例如 xiaohongshu / bilibili / zhihu') },
        required: ['platform'],
      },
      call: ({ platform }, exec) => client.get(`/api/agent/analytics/${enc(platform)}`, undefined, sig(exec)),
    }),
  ]
}
