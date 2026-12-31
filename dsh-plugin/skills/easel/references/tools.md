# Easel 工具索引

所有工具按当前会话实际列出的名称/schema 调用（下面的名称是默认注册名）。带 `*` 的工具
会触发用户审批（`tools/pre-execute` → dsh 审批 UI）。返回通常是 JSON；列表类结果可能包在
`{ items: [...] }` 中。

## 系统 / 连接

| 工具 | 作用 | 关键参数 |
|---|---|---|
| `easel_status` | Engine 状态汇总（runtime/gateway/技能数/画像/产物/频道登录数） | 无 |
| `easel_connection_help` | 连接排障步骤（本地返回，不请求 Engine） | 无 |
| `env_status` | 环境工具体检（Node/ffmpeg/Playwright 等） | `refresh?` |
| `env_install`* | 后台安装环境工具，返回 jobId | `id` |
| `env_job_status` | 查询安装进度 | `jobId` |

## 我的频道（账号）

| 工具 | 作用 | 关键参数 |
|---|---|---|
| `list_channel_platforms` | 平台列表 + 规则 + 是否已登录 | 无 |
| `get_channel_platform` | 单平台规则与登录态 | `platform` |
| `list_channels` | 账号列表及登录状态 | 无 |
| `account_whoami` | 真校验登录态/昵称（短暂起浏览器，带缓存） | `platform`, `force?` |
| `account_login_start` | 启动扫码/窗口登录 | `platform`, `restart?` |
| `account_login_status` | 轮询登录状态（含二维码路径 `qr`） | `platform` |
| `account_login_sms` | 提交登录短信验证码 | `platform`, `code` |
| `account_save_credentials`* | 保存公众号 AppID/AppSecret 并验证 | `platform`,`appId`,`appSecret`,`name?`,`author?` |
| `account_logout`* | 退出账号并清登录态 | `platform` |

## 热点发现

| 工具 | 作用 | 关键参数 |
|---|---|---|
| `list_trends` | 拉取热榜（按来源分组） | `platforms?`, `limit?` |
| `list_trend_sources` | 热点数据源列表 | 无 |
| `create_trend_source`* | 新增 RSS/HTTP/Python 数据源 | `type`,`label`,`url?`,`method?`,`body?`,`headers?`,`refresh_seconds?`,`script_id?`,`script_code?`,`script_name?` |
| `update_trend_source`* | 启停数据源 | `id`,`enabled` |
| `delete_trend_source`* | 删除自定义数据源 | `id` |

## 选题与内容日历

| 工具 | 作用 | 关键参数 |
|---|---|---|
| `list_ideas` | 选题列表（可按状态筛选） | `status?` |
| `create_idea` | 新建选题 | `title`,`note?`,`source?`,`source_url?`,`status?` |
| `update_idea` | 更新选题（未传字段保留原值） | `id`, 其余可选 |
| `delete_idea`* | 删除选题 | `id` |
| `list_schedule` | 内容日历条目（可按 kind/status 筛选） | `kind?`, `status?` |
| `create_schedule_item` | 新建日历条目（内容/活动） | `title`,`date`,`time?`,`platform?`,`status?`,`kind?`,`note?`,`url?`,`event_type?`,`end_date?` |
| `update_schedule_item` | 更新日历条目（未传字段保留原值） | `id`, 其余可选 |
| `delete_schedule_item`* | 删除日历条目 | `id` |
| `schedule_context` | 未来 N 天规划摘要 | `days?` |

## 发布

| 工具 | 作用 | 关键参数 |
|---|---|---|
| `get_publishing_policy` | 发布策略（automated / manual） | 无 |
| `publish_prepare` | 发布前预检（字数/媒体/草稿/登录态） | `platform`,`title?`,`body?`,`tags?`,`media?`,`draft?` |
| `publish_submit`* | 提交发布（真发/存草稿） | `platform`,`title?`,`body?`,`tags?`,`media?`,`persona?`,`draft?` |
| `publish_status` | 查询异步发布状态 | `platform` |
| `publish_submit_sms`* | 提交发布短信验证码 | `platform`,`code` |
| `export_manual_publish` | 人工审核导出稿件 ZIP（不发布） | `platform`,`title`,`body`,`tags?`,`media?`,`reviewed` |

`media` 是相对 `outputs/` 的路径数组（用 `list_outputs` 查）。

## 内容库 / 产物

| 工具 | 作用 | 关键参数 |
|---|---|---|
| `list_outputs` | 产物树（项目/文件/meta） | 无 |
| `read_output` | 读取产物文本；二进制返回 `isBinary` + `previewPath` | `path` |
| `delete_output`* | 删除文件/项目目录（系统目录受保护） | `path` |

## 账号画像

| 工具 | 作用 | 关键参数 |
|---|---|---|
| `list_personas` | 画像列表 | 无 |
| `get_persona` | 画像内容 + 六维文件 | `name` |
| `save_persona_file` | 保存某个 `.md` 文件 | `name`,`filename`,`content` |
| `delete_persona`* | 删除整个画像 | `name` |
| `build_profile` | 创建画像（基线 + 后台 AI 增强） | `name`,`form?` |
| `profile_build_status` | 查询增强进度 | `name` |

## 数据复盘

| 工具 | 作用 | 关键参数 |
|---|---|---|
| `analytics_platforms` | 可取数平台与登录态 | 无 |
| `fetch_analytics` | 抓取某平台账号创作数据 | `platform` |
