/** 热点/发现工具：热榜聚合与自定义数据源管理。 */
import { boolProp, makeTool, numberProp, objectProp, textProp } from '../utils.js'

const enc = (value) => encodeURIComponent(String(value))

export function createDiscoverTools(client) {
  const sig = (exec) => ({ signal: exec?.signal })
  return [
    makeTool({
      name: 'list_trends',
      title: '获取实时热榜',
      cardKind: 'search',
      description: '获取热点雷达热榜数据（按数据源分组：微博/抖音/知乎/B站/百度/头条与自定义源）。platforms 可用逗号分隔的来源 id 限定；不传用默认来源。',
      parameters: {
        properties: {
          platforms: textProp('逗号分隔的数据源 id（可选），如 weibo,douyin'),
          limit: numberProp('每个来源最多返回条数（默认 12，上限 30）'),
        },
      },
      call: ({ platforms, limit }, exec) => client.get('/api/agent/trends', { platforms, limit }, sig(exec)),
    }),
    makeTool({
      name: 'list_trend_sources',
      title: '列出热点数据源',
      cardKind: 'read',
      description: '列出热点数据源（内置与自定义）及其启用状态、可选的本地脚本。',
      parameters: { properties: {} },
      call: (_args, exec) => client.get('/api/agent/trends/sources', undefined, sig(exec)),
    }),
    makeTool({
      name: 'create_trend_source',
      title: '新增热点数据源',
      cardKind: 'edit',
      description: '新增自定义热点数据源：RSS/Atom 订阅（type=rss + url）、HTTP 接口（type=http + url，可选 method/body/headers）或本地 Python 脚本（type=python + script_id 或 script_code）。属于配置变更，会请求用户审批。',
      parameters: {
        properties: {
          type: textProp('来源类型：rss | http | python'),
          label: textProp('来源名称（1-80 字符）'),
          url: textProp('RSS 或 HTTP 接口地址（rss/http 必填）'),
          method: textProp('HTTP 方法：GET | POST（默认 GET）'),
          body: objectProp('HTTP POST 请求体 JSON（可选）'),
          headers: objectProp('请求头 JSON（可选）'),
          refresh_seconds: numberProp('刷新间隔秒数（默认 300）'),
          script_id: textProp('本地脚本 id（python 类型，可选）'),
          script_code: textProp('Python 采集脚本代码（python 类型，可选）'),
          script_name: textProp('脚本文件名（可选，默认 collector.py）'),
        },
        required: ['type', 'label'],
      },
      call: (args, exec) => {
        const body = { ...args }
        if (body.method === undefined) delete body.method
        return client.post('/api/agent/trends/sources', body, sig(exec))
      },
    }),
    makeTool({
      name: 'update_trend_source',
      title: '启停热点数据源',
      cardKind: 'edit',
      description: '启用或停用某个热点数据源（内置源可停用，自定义源可启停）。属于配置变更，会请求用户审批。',
      parameters: {
        properties: {
          id: textProp('数据源 id'),
          enabled: boolProp('true 启用 / false 停用'),
        },
        required: ['id', 'enabled'],
      },
      call: ({ id, enabled }, exec) => client.put(`/api/agent/trends/sources/${enc(id)}`, { enabled }, sig(exec)),
    }),
    makeTool({
      name: 'delete_trend_source',
      title: '删除热点数据源',
      cardKind: 'delete',
      description: '删除自定义热点数据源（内置源只能停用、不能删除）。属于配置变更，会请求用户审批。',
      parameters: {
        properties: { id: textProp('数据源 id') },
        required: ['id'],
      },
      call: ({ id }, exec) => client.delete(`/api/agent/trends/sources/${enc(id)}`, undefined, sig(exec)),
    }),
  ]
}
