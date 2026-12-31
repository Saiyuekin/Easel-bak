/** 策划工具：选题库与内容日历（排期/平台活动）。 */
import { makeTool, numberProp, pruneUndefined, textProp } from '../utils.js'

const enc = (value) => encodeURIComponent(String(value))

export function createPlanningTools(client) {
  const sig = (exec) => ({ signal: exec?.signal })
  return [
    makeTool({
      name: 'list_ideas',
      title: '列出选题库',
      cardKind: 'read',
      description: '列出选题库条目（可按状态筛选：pending 待做 / doing 进行中 / done 已完成）。',
      parameters: {
        properties: { status: textProp('状态筛选（可选）：pending | doing | done') },
      },
      call: async ({ status }, exec) => {
        const ideas = await client.get('/api/agent/ideas', undefined, sig(exec))
        if (!status || !Array.isArray(ideas)) return ideas
        return ideas.filter((idea) => idea && idea.status === status)
      },
    }),
    makeTool({
      name: 'create_idea',
      title: '新建选题',
      cardKind: 'edit',
      description: '在选题库新建一条选题（标题、备注角度、来源与来源链接）。source_url 需为合法 http(s) 地址。',
      parameters: {
        properties: {
          title: textProp('选题标题'),
          note: textProp('备注/角度（可选）'),
          source: textProp('来源（如：热点、爆款拆解、手动）'),
          source_url: textProp('原始来源链接 http(s)（可选）'),
          status: textProp('状态：pending | doing | done（默认 pending）'),
        },
        required: ['title'],
      },
      call: (args, exec) => client.post('/api/agent/ideas', pruneUndefined({
        title: args.title, note: args.note, source: args.source, status: args.status,
        ...(args.source_url !== undefined ? { source_url: args.source_url } : {}),
      }), sig(exec)),
    }),
    makeTool({
      name: 'update_idea',
      title: '更新选题',
      cardKind: 'edit',
      description: '更新选题字段（标题/备注/来源/链接/状态），未传字段保持原值。',
      parameters: {
        properties: {
          id: textProp('选题 id'),
          title: textProp('新标题（可选）'),
          note: textProp('新备注（可选）'),
          source: textProp('新来源（可选）'),
          source_url: textProp('新来源链接 http(s)（可选）'),
          status: textProp('新状态：pending | doing | done（可选）'),
        },
        required: ['id'],
      },
      call: async ({ id, ...patch }, exec) => {
        const ideas = await client.get('/api/agent/ideas', undefined, sig(exec))
        const current = Array.isArray(ideas) ? ideas.find((idea) => idea && idea.id === id) : undefined
        if (!current) throw new Error(`选题不存在：${id}`)
        const merged = {
          title: current.title || '',
          note: current.note || '',
          source: current.source || '',
          status: current.status || 'pending',
          ...(current.source_url ? { source_url: current.source_url } : {}),
          ...pruneUndefined(patch),
        }
        return client.put(`/api/agent/ideas/${enc(id)}`, merged, sig(exec))
      },
    }),
    makeTool({
      name: 'delete_idea',
      title: '删除选题',
      cardKind: 'delete',
      description: '删除选题库中的一条选题（不可恢复）。会请求用户审批。',
      parameters: {
        properties: { id: textProp('选题 id') },
        required: ['id'],
      },
      call: ({ id }, exec) => client.delete(`/api/agent/ideas/${enc(id)}`, undefined, sig(exec)),
    }),
    makeTool({
      name: 'list_schedule',
      title: '查看内容日历',
      cardKind: 'read',
      description: '列出内容日历全部条目（内容排期与平台活动），可按 kind/status 筛选。',
      parameters: {
        properties: {
          kind: textProp('筛选：content 内容 | event 平台活动（可选）'),
          status: textProp('筛选：idea | draft | scheduled | published（可选）'),
        },
      },
      call: async ({ kind, status }, exec) => {
        const items = await client.get('/api/agent/schedule', undefined, sig(exec))
        if (!Array.isArray(items)) return items
        return items.filter((item) => item && (!kind || item.kind === kind) && (!status || item.status === status))
      },
    }),
    makeTool({
      name: 'create_schedule_item',
      title: '新建日历条目',
      cardKind: 'edit',
      description: '在内容日历新建条目：内容排期（kind=content，status=idea/draft/scheduled/published）或平台活动/节日（kind=event，带 event_type 与 end_date）。',
      parameters: {
        properties: {
          title: textProp('标题'),
          date: textProp('日期 YYYY-MM-DD'),
          time: textProp('时间 HH:MM（可选）'),
          platform: textProp('平台名称或 id（可选）'),
          status: textProp('状态：idea | draft | scheduled | published（默认 idea）'),
          kind: textProp('类型：content | event（默认 content）'),
          note: textProp('备注（可选）'),
          url: textProp('已发布链接（可选）'),
          event_type: textProp('活动类型（event 专属）：节日 | 电商 | 平台活动 | 行业'),
          end_date: textProp('活动结束日期（event 专属，可选）'),
        },
        required: ['title', 'date'],
      },
      call: (args, exec) => client.post('/api/agent/schedule', pruneUndefined({
        title: args.title, date: args.date, time: args.time || '', platform: args.platform || '',
        status: args.status || 'idea', kind: args.kind || 'content', note: args.note || '',
        url: args.url || '', event_type: args.event_type || '', end_date: args.end_date || '',
        source: 'chat',
      }), sig(exec)),
    }),
    makeTool({
      name: 'update_schedule_item',
      title: '更新日历条目',
      cardKind: 'edit',
      description: '更新内容日历条目的字段（改期、状态、平台、备注、链接等），未传字段保持原值。',
      parameters: {
        properties: {
          id: textProp('日历条目 id'),
          title: textProp('新标题（可选）'),
          date: textProp('新日期 YYYY-MM-DD（可选）'),
          time: textProp('新时间 HH:MM（可选）'),
          platform: textProp('新平台（可选）'),
          status: textProp('新状态（可选）'),
          note: textProp('新备注（可选）'),
          url: textProp('已发布链接（可选）'),
          event_type: textProp('活动类型（可选）'),
          end_date: textProp('活动结束日期（可选）'),
        },
        required: ['id'],
      },
      call: async ({ id, ...patch }, exec) => {
        const items = await client.get('/api/agent/schedule', undefined, sig(exec))
        const current = Array.isArray(items) ? items.find((item) => item && item.id === id) : undefined
        if (!current) throw new Error(`日历条目不存在：${id}`)
        const merged = {
          title: current.title || '',
          date: current.date || '',
          platform: current.platform || '',
          time: current.time || '',
          status: current.status || 'idea',
          note: current.note || '',
          kind: current.kind || 'content',
          url: current.url || '',
          source: current.source || 'manual',
          event_type: current.event_type || '',
          end_date: current.end_date || '',
          ...pruneUndefined(patch),
        }
        return client.put(`/api/agent/schedule/${enc(id)}`, merged, sig(exec))
      },
    }),
    makeTool({
      name: 'delete_schedule_item',
      title: '删除日历条目',
      cardKind: 'delete',
      description: '删除内容日历中的一条条目。会请求用户审批。',
      parameters: {
        properties: { id: textProp('日历条目 id') },
        required: ['id'],
      },
      call: ({ id }, exec) => client.delete(`/api/agent/schedule/${enc(id)}`, undefined, sig(exec)),
    }),
    makeTool({
      name: 'schedule_context',
      title: '查看日历规划摘要',
      cardKind: 'read',
      description: '读取未来若干天的内容规划摘要（发布节奏/断更缺口/待发排期/临近节点与建议）。',
      parameters: { properties: { days: numberProp('查看未来天数（默认 14，上限 90）') } },
      call: ({ days }, exec) => client.get('/api/agent/schedule/context', { days }, sig(exec)),
    }),
  ]
}
