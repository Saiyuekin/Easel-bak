# Easel 五层工作流

Easel 的内容运营围绕五层闭环：**发现 → 策划 → 创作 → 发布 → 归因**。工具负责数据与动作，
技能库（`skills/builtin/*/SKILL.md`）负责每类内容的具体做法；做任务前按需加载对应技能。

## 1. 发现

- `list_trends` 拉热榜（可指定来源/条数）→ 挑选适合账号赛道的热点。
- 用户要的管理动作：`list_trend_sources` 看来源；`create_trend_source` / `update_trend_source` /
  `delete_trend_source` 管理 RSS/HTTP/本地脚本数据源（* 需审批）。
- 产物：用 `create_idea` 把值得做的热点收进选题库（带 `source` 与 `source_url`）。

## 2. 策划

- `list_ideas` / `create_idea` / `update_idea` 管理选题状态（pending → doing → done）。
- `list_schedule` / `create_schedule_item` / `update_schedule_item` 维护内容日历
  （内容排期 kind=content；节日/平台活动 kind=event）。
- `schedule_context` 看近期节奏、断更缺口与建议。
- 账号画像：`list_personas` / `get_persona` / `save_persona_file` 保持「内容像账号本人」；
  新账号可用 `build_profile` 快速建立基线。

## 3. 创作

- 按 Easel 技能库里的流程规范产出内容（文案、卡片、图片、音频、视频等），把成品与素材写入
  `outputs/<项目>/`（含 `meta.json` 更好）。
- 完成后用 `list_outputs` 找到产物相对路径，`read_output` 确认内容；媒体文件可用
  `previewPath`（→ `/plugins/dsh-plugin-easel/media/<相对路径>`）在 dsh web 中预览。
- 需要外部素材/资料用内置 web 工具（`web_search`/`web_fetch`）或 shell 工具。

## 4. 发布

1. `list_channel_platforms` / `get_channel_platform` 确认平台规则与登录态；未登录先引导用户到
   「我的频道」登录（`account_login_start` → `account_login_status`，必要时 `account_login_sms`）。
2. `publish_prepare` 预检（根据返回的 errors/warnings 调整标题、正文、媒体或 draft 设置）。
3. 向用户确认「平台 + 标题 + 是否定时/存草稿」→ `publish_submit`（* 审批）。
4. 异步链路（如抖音）：`publish_status` 轮询；遇 `sms_required` 让用户提供验证码后
   `publish_submit_sms`（* 审批）。失败或结果不明**不重试**，核对平台后台。
5. 人工审核模式（`get_publishing_policy` 返回 manual）：用 `export_manual_publish`（`reviewed=true`
   表示用户已审核），把稿件/ZIP 交给用户到官方发布页提交；回填链接用 `update_schedule_item`
   写入 `url` 并把状态改为 `published`，或 `create_schedule_item` 记录。

## 5. 归因

- `analytics_platforms` 看哪些平台可取数；`fetch_analytics` 抓取数据。
- 把有效结论写回画像（`get_persona` → `save_persona_file`，例如 memory.md）。

## 产物与路径约定

- 所有媒体路径（发布 `media`、`read_output` 的 `path`）都是**相对 `outputs/`** 的路径，
  例如 `老街探店/封面.png`。
- 系统目录（`_login`、`_schedule.json`、`_ideas.json` 等以 `_` 开头或受保护的目录）不可删除。
