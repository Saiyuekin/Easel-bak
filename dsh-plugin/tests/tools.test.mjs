import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createTools } from '../lib/tools/index.js'
import { RISK_ASK } from '../lib/approval.js'
import { fakeClient } from './helpers.mjs'

const EXPECTED = [
  // channels
  'list_channel_platforms', 'get_channel_platform', 'list_channels', 'account_whoami',
  'account_login_start', 'account_login_status', 'account_login_sms',
  'account_save_credentials', 'account_logout',
  // discover
  'list_trends', 'list_trend_sources', 'create_trend_source', 'update_trend_source', 'delete_trend_source',
  // planning
  'list_ideas', 'create_idea', 'update_idea', 'delete_idea',
  'list_schedule', 'create_schedule_item', 'update_schedule_item', 'delete_schedule_item', 'schedule_context',
  // publish
  'get_publishing_policy', 'publish_prepare', 'publish_submit', 'publish_status',
  'publish_submit_sms', 'export_manual_publish',
  // library
  'list_outputs', 'read_output', 'delete_output',
  // profile
  'list_personas', 'get_persona', 'save_persona_file', 'delete_persona', 'build_profile', 'profile_build_status',
  // analytics
  'analytics_platforms', 'fetch_analytics',
  // ops
  'easel_status', 'easel_connection_help', 'env_status', 'env_install', 'env_job_status',
]

test('registers the full expected tool surface with unique names', () => {
  const tools = createTools(fakeClient({}), { config: {} })
  const names = tools.map((tool) => tool.name)
  assert.equal(names.length, EXPECTED.length)
  assert.deepEqual([...names].sort(), [...EXPECTED].sort())
  assert.equal(new Set(names).size, names.length)
})

test('every tool declares a valid raw ToolDefinition', () => {
  const tools = createTools(fakeClient({}), { config: {} })
  for (const tool of tools) {
    assert.equal(typeof tool.name, 'string')
    assert.ok(tool.description.length > 8, `${tool.name} description too short`)
    assert.equal(tool.parameters.type, 'object')
    assert.equal(tool.parameters.additionalProperties, false)
    assert.equal(typeof tool.parameters.properties, 'object')
    assert.ok(Array.isArray(tool.parameters.required))
    assert.equal(tool.output.schema.type, 'object')
    assert.equal(typeof tool.output.render, 'function')
    assert.equal(typeof tool.execute, 'function')
    const card = tool.presentCall({})
    assert.equal(card.card, 'generic')
    assert.equal(typeof card.title, 'string')
    const rendered = tool.output.render({}, { ok: true })
    assert.ok(Array.isArray(rendered) && rendered[0].type === 'text')
  }
})

test('risk tools are present and every ask-gated name exists', () => {
  const tools = createTools(fakeClient({}), { config: {} })
  const names = new Set(tools.map((tool) => tool.name))
  for (const name of RISK_ASK) assert.ok(names.has(name), `RISK_ASK tool missing: ${name}`)
  for (const name of ['publish_submit', 'publish_submit_sms', 'account_logout', 'account_save_credentials',
    'delete_output', 'delete_persona', 'env_install', 'create_trend_source', 'update_trend_source',
    'delete_trend_source', 'delete_idea', 'delete_schedule_item']) {
    assert.ok(RISK_ASK.has(name), `expected risk tool: ${name}`)
  }
})

test('representative tool calls map to the right Engine paths and bodies', async () => {
  const client = fakeClient({})
  const tools = new Map(createTools(client, { config: {} }).map((tool) => [tool.name, tool]))

  await tools.get('list_channel_platforms').execute({}, {})
  assert.deepEqual(client.calls.at(-1), { method: 'GET', path: '/api/agent/platforms', query: undefined })

  await tools.get('publish_prepare').execute({ platform: 'xiaohongshu', title: '标题', media: ['a.png'] }, {})
  assert.deepEqual(client.calls.at(-1), {
    method: 'POST', path: '/api/agent/publish/prepare',
    body: { platform: 'xiaohongshu', title: '标题', body: '', tags: '', media: ['a.png'], draft: false },
  })

  await tools.get('publish_submit').execute({ platform: 'wechat-oa', title: '标题', body: '正文' }, {})
  assert.equal(client.calls.at(-1).path, '/api/agent/publish/wechat-oa')

  await tools.get('list_trends').execute({ platforms: 'weibo,douyin', limit: 5 }, {})
  assert.deepEqual(client.calls.at(-1).query, { platforms: 'weibo,douyin', limit: 5 })

  await tools.get('create_schedule_item').execute({ title: '探店', date: '2027-01-01' }, {})
  assert.equal(client.calls.at(-1).body.source, 'chat')
  assert.equal(client.calls.at(-1).body.kind, 'content')
})

test('update_idea and update_schedule_item merge existing records before PUT', async () => {
  const client = fakeClient({
    'GET /api/agent/ideas': [{ id: 'i1', title: '原标题', note: 'n', source: '热点', status: 'pending', source_url: 'https://example.com/a' }],
    'PUT /api/agent/ideas/i1': { id: 'i1', status: 'doing' },
    'GET /api/agent/schedule': [{ id: 's1', title: '日历条目', date: '2027-01-02', time: '', platform: '小红书', status: 'scheduled', note: '', kind: 'content', url: '', source: 'manual', event_type: '', end_date: '' }],
    'PUT /api/agent/schedule/s1': { id: 's1', time: '20:00' },
  })
  const tools = new Map(createTools(client, { config: {} }).map((tool) => [tool.name, tool]))

  await tools.get('update_idea').execute({ id: 'i1', status: 'doing' }, {})
  const ideaPut = client.calls.find((call) => call.method === 'PUT' && call.path === '/api/agent/ideas/i1')
  assert.equal(ideaPut.body.title, '原标题')
  assert.equal(ideaPut.body.status, 'doing')
  assert.equal(ideaPut.body.source_url, 'https://example.com/a')

  await tools.get('update_schedule_item').execute({ id: 's1', time: '20:00' }, {})
  const schedulePut = client.calls.find((call) => call.method === 'PUT' && call.path === '/api/agent/schedule/s1')
  assert.equal(schedulePut.body.title, '日历条目')
  assert.equal(schedulePut.body.date, '2027-01-02')
  assert.equal(schedulePut.body.time, '20:00')
})

test('missing records produce readable errors before PUT', async () => {
  const client = fakeClient({ 'GET /api/agent/ideas': [], 'GET /api/agent/schedule': [] })
  const tools = new Map(createTools(client, { config: {} }).map((tool) => [tool.name, tool]))
  await assert.rejects(() => tools.get('update_idea').execute({ id: 'nope', status: 'done' }, {}), /选题不存在/)
  await assert.rejects(() => tools.get('update_schedule_item').execute({ id: 'nope', title: 'x' }, {}), /日历条目不存在/)
})

test('read_output adds previewPath for binary files', async () => {
  const client = fakeClient({
    'GET /api/agent/output': { path: '老街探店/封面.png', kind: 'image', isBinary: true, content: '' },
  })
  const tools = new Map(createTools(client, { config: {} }).map((tool) => [tool.name, tool]))
  const value = await tools.get('read_output').execute({ path: '老街探店/封面.png' }, {})
  const expected = `/plugins/dsh-plugin-easel/media/${encodeURIComponent('老街探店')}/${encodeURIComponent('封面.png')}`
  assert.equal(value.previewPath, expected)
})

test('array results are wrapped as { items } and errors propagate', async () => {
  const client = fakeClient({
    'GET /api/agent/channels': [{ platform: 'xiaohongshu', loggedIn: true }],
    'POST /api/agent/publish/xiaohongshu': new Error('Engine said no'),
  })
  const tools = new Map(createTools(client, { config: {} }).map((tool) => [tool.name, tool]))
  const value = await tools.get('list_channels').execute({}, {})
  assert.deepEqual(value, { items: [{ platform: 'xiaohongshu', loggedIn: true }] })
  await assert.rejects(() => tools.get('publish_submit').execute({ platform: 'xiaohongshu', title: 't', body: 'b' }, {}), /Engine said no/)
})

test('easel_connection_help is local and returns troubleshooting steps', async () => {
  const client = fakeClient({})
  const tools = new Map(createTools(client, { config: { engineUrl: 'http://127.0.0.1:7860' } }).map((tool) => [tool.name, tool]))
  const value = await tools.get('easel_connection_help').execute({}, {})
  assert.equal(client.calls.length, 0)
  assert.ok(Array.isArray(value.steps) && value.steps.length >= 4)
  assert.equal(value.engineUrl, 'http://127.0.0.1:7860')
})

test('tool card kinds reflect action semantics', () => {
  const tools = new Map(createTools(fakeClient({}), { config: {} }).map((tool) => [tool.name, tool]))
  assert.equal(tools.get('list_trends').presentCall({}).kind, 'search')
  assert.equal(tools.get('delete_output').presentCall({}).kind, 'delete')
  assert.equal(tools.get('publish_submit').presentCall({}).kind, 'execute')
  assert.equal(tools.get('list_channels').presentCall({}).kind, 'read')
})
