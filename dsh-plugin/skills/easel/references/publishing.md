# Easel 发布与账号安全指南

发布是对外公开动作，账号登录态是敏感资源。遵守下面的顺序与红线。

## 发布前

1. **先确认平台与登录态**：`list_channel_platforms` / `get_channel_platform` 拿到平台规则与
   `loggedIn`。未登录时先让用户到「我的频道」完成登录（`account_login_start` →
   `account_login_status`；需要短信验证时用 `account_login_sms`）。
2. **先预检**：`publish_prepare`。按返回的 `errors` 修正后再预检直到 `ok: true`；
   `warnings`（如未登录、公众号后台未登录）要如实告知用户。
3. **按平台规则适配内容**：标题/正文字数上限、必须带图/仅视频/图文不能混发、是否可存草稿，
   都以 `publish_prepare` / `get_channel_platform` 返回为准——不要凭记忆或经验假设。
4. **向用户确认**：复述目标平台、标题、正文要点、媒体、是否定时/存草稿，得到用户明确同意。
   `publish_submit` 会强制弹出 dsh 审批框；用户拒绝就停下，不要换其他工具绕过。

## 发布中

- `publish_submit` 只调用一次。若返回失败或「结果不明/未核实」：
  **不要自动重试**，先用 `publish_status` 查询，或提示用户到平台后台核对。
- 异步发布（如抖音）：`publish_status` 轮询 `starting / sms_required / verifying / success / error`；
  `sms_required` 时请用户提供验证码，再 `publish_submit_sms`（* 审批）。
- 平台支持存草稿（目前今日头条 `draft: true`）时，明确向用户确认要「存草稿」还是「发布」。
- 公众号（wechat-oa）：需要先在账号页扫码登录「公众号后台」；正文可用 Markdown，首图作封面。

## 人工审核发布（manual 模式）

`get_publishing_policy` 返回 `mode: "manual"` 时不允许自动提交发布：
用 `export_manual_publish`（`reviewed: true` 表示用户已人工审核内容）生成稿件/ZIP，
交给用户在平台官方发布页亲自提交；绝不声称已经发布过。

## 账号凭证与退出

- `account_save_credentials`（AppID/AppSecret）、`account_logout` 都需要用户审批；
  回复里永不复述 AppSecret、验证码、cookie、token。
- 不要读取 `.env`、登录态文件或浏览器 profile 来绕过工具获取凭证。
- 用户只想看看登录状态时用 `list_channels` / `account_whoami`（不要轻易退出登录）。

## 删除类操作

`delete_output`、`delete_persona`、`delete_idea`、`delete_schedule_item`、数据源删除都不可恢复，
先复述要删除的对象并得到用户确认；执行时也会再走 dsh 审批。
