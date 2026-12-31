/** tools/pre-execute approval gate for irreversible or credential-affecting tools. */

/**
 * Tool names that require explicit user approval (returned as { kind: 'ask' } from the
 * tools/pre-execute waterfall, which the tool pipeline forwards to dsh's approval UI).
 */
export const RISK_ASK = Object.freeze(new Set([
  'publish_submit',
  'publish_submit_sms',
  'account_logout',
  'account_save_credentials',
  'delete_output',
  'delete_persona',
  'env_install',
  'create_trend_source',
  'update_trend_source',
  'delete_trend_source',
  'delete_idea',
  'delete_schedule_item',
]))

const ASK_MESSAGES = {
  publish_submit: {
    zh: '即将向平台公开发布内容，确认继续吗？',
    en: 'This will publish content to a platform. Continue?',
  },
  publish_submit_sms: {
    zh: '即将提交短信验证码完成平台验证，确认继续吗？',
    en: 'This will submit an SMS code to complete platform verification. Continue?',
  },
  account_logout: {
    zh: '即将退出平台账号登录并清除本地登录态，确认继续吗？',
    en: 'This will log out the platform account and clear local login state. Continue?',
  },
  account_save_credentials: {
    zh: '即将保存平台 AppID/AppSecret 凭证并验证，确认继续吗？',
    en: 'This will save platform credentials. Continue?',
  },
  delete_output: {
    zh: '即将删除内容库中的文件或整个项目目录（不可恢复），确认继续吗？',
    en: 'This will permanently delete files from the content library. Continue?',
  },
  delete_persona: {
    zh: '即将删除整个账号画像目录（不可恢复），确认继续吗？',
    en: 'This will permanently delete the account persona directory. Continue?',
  },
  env_install: {
    zh: '即将在本机安装环境工具（会下载并运行安装程序），确认继续吗？',
    en: 'This will install a local environment tool. Continue?',
  },
  create_trend_source: {
    zh: '即将新增自定义热点数据源（可能请求外部地址或运行脚本），确认继续吗？',
    en: 'This will add a custom trend source (network access or script). Continue?',
  },
  update_trend_source: {
    zh: '即将启停热点数据源，确认继续吗？',
    en: 'This will toggle a trend source. Continue?',
  },
  delete_trend_source: {
    zh: '即将删除自定义热点数据源，确认继续吗？',
    en: 'This will delete a custom trend source. Continue?',
  },
  delete_idea: {
    zh: '即将删除选题（不可恢复），确认继续吗？',
    en: 'This will permanently delete the idea. Continue?',
  },
  delete_schedule_item: {
    zh: '即将删除内容日历条目，确认继续吗？',
    en: 'This will delete the calendar item. Continue?',
  },
}

export function askForTool(name) {
  if (!RISK_ASK.has(name)) return undefined
  const message = ASK_MESSAGES[name] || { zh: '该操作需要你的确认，确认继续吗？', en: 'This action needs your approval. Continue?' }
  return {
    kind: 'ask',
    reason: message.en,
    displayReason: message,
  }
}

/**
 * Waterfall listener for ctx.on('tools/pre-execute', handler).
 * Risk tools ask; every other tool passes through to the next listener.
 */
export async function preExecuteGate(exec, next) {
  const decision = askForTool(exec && exec.name)
  if (decision) return decision
  return next()
}

export { ASK_MESSAGES }
