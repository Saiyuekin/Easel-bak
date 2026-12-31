/** 发布工具：发布策略、预检、提交（需审批）、状态轮询、短信验证码、人工审核导出。 */
import { arrayProp, boolProp, makeTool, textProp } from '../utils.js'

const enc = (value) => encodeURIComponent(String(value))

export function createPublishTools(client) {
  const sig = (exec) => ({ signal: exec?.signal })
  return [
    makeTool({
      name: 'get_publishing_policy',
      title: '读取发布策略',
      cardKind: 'read',
      description: '读取当前发布策略：mode=automated 表示允许自动发布；mode=manual 表示只能人工审核后复制/导出，在平台官方页提交。',
      parameters: { properties: {} },
      call: (_args, exec) => client.get('/api/agent/publishing-policy', undefined, sig(exec)),
    }),
    makeTool({
      name: 'publish_prepare',
      title: '发布前预检',
      cardKind: 'read',
      description: '发布前预检：校验平台是否存在、标题/正文字数是否超限、媒体是否满足要求（必须带图/仅视频/图文不能混发）、是否支持存草稿，并返回平台规则与登录态警告。返回 ok/errors/warnings，不产生任何发布副作用。',
      parameters: {
        properties: {
          platform: textProp('平台 id（例如 xiaohongshu / douyin / zhihu / wechat-oa / twitter-x）'),
          title: textProp('标题（可选）'),
          body: textProp('正文/文案（可选）'),
          tags: textProp('话题标签（可选）'),
          media: arrayProp('媒体文件路径数组（相对 outputs/，例如 ["老街探店/封面.png"]）'),
          draft: boolProp('是否存草稿（仅今日头条支持）'),
        },
        required: ['platform'],
      },
      call: (args, exec) => client.post('/api/agent/publish/prepare', {
        platform: args.platform,
        title: args.title || '',
        body: args.body || '',
        tags: args.tags || '',
        media: args.media || [],
        draft: Boolean(args.draft),
      }, sig(exec)),
    }),
    makeTool({
      name: 'publish_submit',
      title: '提交发布',
      cardKind: 'execute',
      description: '向指定平台提交发布（会真正公开发布或存草稿，取决于平台与 draft 参数）。提交前应先用 publish_prepare 预检并取得用户确认；本工具强制经过用户审批。失败或结果不明时不要自动重试，先用 publish_status 或平台后台核对。',
      parameters: {
        properties: {
          platform: textProp('平台 id'),
          title: textProp('标题（可选，正文开头自动兜底）'),
          body: textProp('正文/文案'),
          tags: textProp('话题标签（可选）'),
          media: arrayProp('媒体文件路径数组（相对 outputs/）'),
          persona: textProp('画像名（可选）'),
          draft: boolProp('是否存草稿（仅今日头条）'),
        },
        required: ['platform'],
      },
      call: (args, exec) => client.post(`/api/agent/publish/${enc(args.platform)}`, {
        title: args.title || '',
        body: args.body || '',
        tags: args.tags || '',
        media: args.media || [],
        persona: args.persona || '',
        draft: Boolean(args.draft),
      }, sig(exec)),
    }),
    makeTool({
      name: 'publish_status',
      title: '查询发布状态',
      cardKind: 'read',
      description: '轮询异步发布状态：starting / sms_required（需短信验证）/ verifying / success / error。适用于抖音等异步发布链路。',
      parameters: {
        properties: { platform: textProp('平台 id') },
        required: ['platform'],
      },
      call: ({ platform }, exec) => client.get(`/api/agent/publish/${enc(platform)}/status`, undefined, sig(exec)),
    }),
    makeTool({
      name: 'publish_submit_sms',
      title: '提交发布短信验证码',
      cardKind: 'execute',
      description: '发布触发风控短信墙（publish_status 返回 sms_required）时，提交用户收到的 4-8 位数字验证码继续发布流程。会请求用户审批。',
      parameters: {
        properties: {
          platform: textProp('平台 id'),
          code: textProp('短信验证码（4-8 位数字）'),
        },
        required: ['platform', 'code'],
      },
      call: ({ platform, code }, exec) => client.post(`/api/agent/publish/${enc(platform)}/sms`, { code }, sig(exec)),
    }),
    makeTool({
      name: 'export_manual_publish',
      title: '人工审核导出稿件',
      cardKind: 'edit',
      description: '人工审核发布模式：按平台生成稿件与素材交接包（ZIP，写入 outputs），不联系平台、不标记已发布。需要 reviewed=true 表示用户已人工审核。',
      parameters: {
        properties: {
          platform: textProp('平台 id'),
          title: textProp('标题'),
          body: textProp('正文'),
          tags: textProp('话题标签（可选）'),
          media: arrayProp('媒体文件路径数组（相对 outputs/，可选）'),
          reviewed: boolProp('用户是否已人工审核（true 才允许导出）'),
        },
        required: ['platform', 'title', 'body', 'reviewed'],
      },
      call: (args, exec) => client.post(`/api/agent/manual-publish/${enc(args.platform)}/export`, {
        title: args.title || '',
        body: args.body || '',
        tags: args.tags || '',
        media: args.media || [],
        reviewed: Boolean(args.reviewed),
      }, sig(exec)),
    }),
  ]
}
