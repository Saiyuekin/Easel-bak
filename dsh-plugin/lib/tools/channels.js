/** 频道/账号工具：我的频道（平台规格）、登录、凭证、退出。 */
import { boolProp, makeTool, textProp } from '../utils.js'

const enc = (value) => encodeURIComponent(String(value))

export function createChannelTools(client) {
  const sig = (exec) => ({ signal: exec?.signal })
  return [
    makeTool({
      name: 'list_channel_platforms',
      title: '列出发布平台与规则',
      cardKind: 'read',
      description: '列出 Easel 支持的发布平台（我的频道）：平台 id/名称、标题与正文字数上限、是否必须带图/视频、是否仅视频、是否支持存草稿、当前是否已登录。发布前先确认平台限制。',
      parameters: { properties: {} },
      call: (_args, exec) => client.get('/api/agent/platforms', undefined, sig(exec)),
    }),
    makeTool({
      name: 'get_channel_platform',
      title: '查看单个平台规则',
      cardKind: 'read',
      description: '查看单个平台的规则（字数上限、媒体要求、草稿能力）与当前账号登录状态。',
      parameters: {
        properties: { platform: textProp('平台 id，例如 xiaohongshu / douyin / zhihu / wechat-oa') },
        required: ['platform'],
      },
      call: ({ platform }, exec) => client.get(`/api/agent/platforms/${enc(platform)}`, undefined, sig(exec)),
    }),
    makeTool({
      name: 'list_channels',
      title: '列出我的频道/账号',
      cardKind: 'read',
      description: '列出所有平台账号（我的频道）及登录状态（loggedIn）、名称与说明。',
      parameters: { properties: {} },
      call: (_args, exec) => client.get('/api/agent/channels', undefined, sig(exec)),
    }),
    makeTool({
      name: 'account_whoami',
      title: '校验账号登录态',
      cardKind: 'read',
      description: '校验某平台账号的真实登录状态并返回昵称/头像（会短暂启动浏览器，带缓存；force=true 强制刷新）。',
      parameters: {
        properties: {
          platform: textProp('平台 id'),
          force: boolProp('是否强制重新校验（忽略缓存）'),
        },
        required: ['platform'],
      },
      call: ({ platform, force }, exec) => client.get(`/api/agent/channels/${enc(platform)}/whoami`, { force }, sig(exec)),
    }),
    makeTool({
      name: 'account_login_start',
      title: '开始账号登录',
      cardKind: 'execute',
      description: '为某平台启动登录流程（扫码或浏览器窗口登录），立即返回状态；随后用 account_login_status 轮询获取二维码/结果。公众号（wechat-oa）走凭证，请用 account_save_credentials。',
      parameters: {
        properties: {
          platform: textProp('平台 id'),
          restart: boolProp('是否强制重启正在进行的登录'),
        },
        required: ['platform'],
      },
      call: ({ platform, restart }, exec) => client.post(`/api/agent/channels/${enc(platform)}/login`, { restart: Boolean(restart) }, sig(exec)),
    }),
    makeTool({
      name: 'account_login_status',
      title: '查询登录状态',
      cardKind: 'read',
      description: '查询某平台登录流程状态（starting / qr_ready / window_login / sms_required / success / expired / error 等），返回值可能包含二维码相对路径 qr。',
      parameters: {
        properties: { platform: textProp('平台 id') },
        required: ['platform'],
      },
      call: ({ platform }, exec) => client.get(`/api/agent/channels/${enc(platform)}/login/status`, undefined, sig(exec)),
    }),
    makeTool({
      name: 'account_login_sms',
      title: '提交登录短信验证码',
      cardKind: 'execute',
      description: '登录流程触发风控短信墙（状态 sms_required）时，提交用户收到的 4-8 位数字验证码继续登录。',
      parameters: {
        properties: {
          platform: textProp('平台 id'),
          code: textProp('短信验证码（4-8 位数字）'),
        },
        required: ['platform', 'code'],
      },
      call: ({ platform, code }, exec) => client.post(`/api/agent/channels/${enc(platform)}/login/sms`, { code }, sig(exec)),
    }),
    makeTool({
      name: 'account_save_credentials',
      title: '保存公众号凭证',
      cardKind: 'execute',
      description: '保存凭证式平台（目前仅公众号 wechat-oa）的 AppID/AppSecret 并调用官方接口验证。属于敏感操作，会请求用户审批。',
      parameters: {
        properties: {
          platform: textProp('平台 id（wechat-oa）'),
          appId: textProp('公众号 AppID'),
          appSecret: textProp('公众号 AppSecret'),
          name: textProp('账号显示名称（可选）'),
          author: textProp('作者名（可选）'),
        },
        required: ['platform', 'appId', 'appSecret'],
      },
      call: ({ platform, appId, appSecret, name, author }, exec) => client.post(
        `/api/agent/channels/${enc(platform)}/credentials`,
        { appId, appSecret, name: name || '', author: author || '' },
        sig(exec),
      ),
    }),
    makeTool({
      name: 'account_logout',
      title: '退出平台账号',
      cardKind: 'delete',
      description: '退出某平台账号登录：清除本地登录态与浏览器 profile（公众号还会清除凭证）。属于敏感操作，会请求用户审批。',
      parameters: {
        properties: { platform: textProp('平台 id') },
        required: ['platform'],
      },
      call: ({ platform }, exec) => client.post(`/api/agent/channels/${enc(platform)}/logout`, {}, sig(exec)),
    }),
  ]
}
