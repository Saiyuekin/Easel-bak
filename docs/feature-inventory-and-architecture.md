# Easel 功能清单、实现逻辑与线上验证归档

> **架构演进（2026-12-31）**：dsh 插件化重构（`dsh-plugin-easel` + Engine `/api/agent/*`）见 [docs/dsh-plugin.md](dsh-plugin.md)；小白优先 UI 设计稿见 [docs/design/novice-first-ux.md](design/novice-first-ux.md)。

> **文档状态**：已归档（v1.0）  
> **归档日期**：2026-12-31  
> **适用范围**：Easel 当前工作区源码 + 线上测试实例  
> **源码基线**：当前仓库工作区（包含未提交的自动化调度、部署面板等改动；以仓库实际文件为准）  
> **线上实例**：`http://81.70.62.157:17860/`（Nginx Basic Auth，realm `Easel Restricted`，通过测试账号认证访问）  
> **验证方式**：源码静态盘点 + `browser-use`（in-app browser）逐页走查 + 真实对话/工具调用/文件落盘验证  
> **配套设计资产**：
> - `.zcode/plans/novice-first-ux-sketches.md`（小白优先体验设计草图与状态流程）
> - `.zcode/plans/novice-first-ux-prototype.html`（小白三件套交互原型）
> - `.zcode/plans/easel-workbench-prototype.html`（完整能力工作台原型）

---

## 摘要

Easel 是一个面向社媒创作者的**本地优先内容工作台**：以 Agent 对话为核心，结合账号画像、热点数据源、选题与内容日历、技能库（媒体生产与发布技能）、内容库、平台账号与分发、创作数据回收，形成「发现 → 策划 → 创作 → 发布 → 归因」的闭环。

整体结构：

| 层 | 技术/位置 | 职责 |
|---|---|---|
| Web 前端 | React 19 + TypeScript + Vite（`web/frontend/`） | 工作台、对话、热点/选题/日历/发布/内容库/账号/画像/技能/设置等页面与交互 |
| 后端 API | FastAPI（`web/app.py`） | 会话流式、任务账本、技能、产物、排期、账号登录、发布、趋势、画像、设置等接口 |
| Agent Harness 适配层 | `easel/harnesses/` | DeepSeek Harness（ACP）、OpenCode、Codex、Hermes、通用 ACP、仅聊天模式（API 直连） |
| 持久化与产物 | 浏览器 `localStorage` + 后端本地文件/目录 | 对话草稿、发布草稿、主题、登录态、`outputs/` 项目产物、`.env`、`outputs/_harness/config.json`、任务账本 SQLite |

线上实例已实测确认：网关已连接、运行引擎为 **DeepSeek Harness**、可用技能 **118 个**（6 个需 API）、环境工具 **7/11 就绪**、10 个发布平台账号入口正常、真实热榜可拉取；真实对话与 25 步 Agent 工具调用成功，产物写入 `outputs/老街周末探店/` 并在内容库中展示与预览。

---

## 1. 功能清单（按模块）

### 1.1 壳层、导航、主题与首次引导

| 能力 | 说明 | 实现位置 |
|---|---|---|
| 主导航 | 工作台 / 对话 / 技能库 / 内容库 / 账号 / 画像 | `web/frontend/src/components/Sidebar.tsx` |
| 工具子导航 | 工作台 / 热点雷达 / 选题库 / 内容日历 / 发布中心 / 爆款拆解（当前源码还包含「自动化」） | `Sidebar.tsx`、`SubNav.tsx`、`App.tsx` |
| 新对话与历史会话 | 新建对话；最近会话列表；旁路会话嵌套；重命名、归档/取消归档、删除 | `Sidebar.tsx`、`lib/store.ts` |
| 连接状态 | 底部展示网关/执行引擎状态；设置入口 | `Sidebar.tsx`、`App.tsx` |
| 主题切换 | 浅色 / 深色；首屏预绘避免闪烁 | `ThemeToggle.tsx`、`index.html`、`styles/index.css`、`styles/theme.css` |
| 首次引导 | 无画像且未看过引导时弹出推荐配置（开始配置 / 先用通用模式）；画像四步向导 | `App.tsx`、`OnboardingWizard.tsx` |
| 设置面板 | 模型配置（六通道）、环境安装、更多设置（代理 + 当前源码中的部署面板） | `SettingsPanel.tsx`、`HarnessSettings.tsx`、`EnvBoard.tsx`、`DeployPanel.tsx` |

**本地存储键（浏览器）**：`easel_theme`、`easel_onboarding_seen`（APP 首次引导）、`easel_sessions`、`easel_active_session`、`easel_tab_session`（标签页会话隔离）、`easel_publish_draft`、`easel_analytics`。

### 1.2 工作台（Dashboard）

| 能力 | 说明 |
|---|---|
| 问候与快捷入口 | 按时段问候；开始对话 / 看热点 / 拆爆款 / 记选题 / 排日历 / 去发布 |
| 统计卡 | 待做选题、待发排期、内容项目、已登录账号（点击跳对应页） |
| 今日热点 | 取热点数据（按数据源分组展示前几条），点击标题直接进入「做成内容」 |
| 选题库 · 待做 | 展示待做/进行中选题，点击做成内容 |
| 近期排期 | 按日期展示未发布内容排期 |
| 最近产物 | 最近内容库项目 |
| 创作数据 | 已登录账号平台切换；粉丝/获赞/关注；对比窗口（较上次/较昨日/较上周/较上月/较去年）；近 7 日指标与环比；最新笔记列表 |
| 首次引导弹窗 | 首次使用弹出画像配置建议（可跳过为通用模式） |

**实现**：`DashboardPage.tsx` 汇总调用 `fetchTrends`、`fetchSchedule`、`fetchOutputs`、`fetchAccounts`、`fetchIdeas`、`fetchAnalyticsPlatforms`、`fetchAccountAnalytics`；`easel_analytics` 缓存账号分析结果；`whoami` 缓存用于登录态自愈。

### 1.3 对话（Agent 核心）

| 能力 | 说明 |
|---|---|
| 流式对话 | 发送消息后 SSE 流式返回；前端打字机按节奏呈现 |
| 思考过程 / 执行步骤 | 展示模型思考内容、工具/执行活动；完成后可折叠查看执行过程 |
| 问答卡片 | Agent 通过 `ask_user` 发出选择题（单选/多选/自定义），提交答案后继续执行 |
| 附件 | 点击/拖拽/粘贴上传图片和文档；超限文件走本机收件箱方案；消息内只显示附件名 |
| 能力菜单（BrushEntry） | 输入框旁「看看能做什么」：分层的技能快捷入口，点选后填入输入框 |
| 停止 / 重试 | 流式期间停止生成（同步停止后端任务并释放会话锁）；最后一轮可重试 |
| 会话持久化与多标签保护 | 会话保存在浏览器 localStorage；`BroadcastChannel` 防多标签并发写同一会话 |
| 断线/刷新恢复 | `pendingTurnId` + job 事件日志（`eventId` 重放）+ `RunRecovery` 组件；刷新后可接回上一轮结果，不会自动重复发提示词 |
| 旁路会话 | 从主会话派生（携带最近 5/10/20/全部轮次上下文），与主对话互不污染；旁路会话可独立对话、删除；支持「带回主会话」形成待带入队列 |
| 待带入队列 | 带回内容随主会话下一次真实请求一并送达，也可「立即发送」；可逐条移除 |
| 产物链接与画廊 | 正文中的 `outputs/` 路径自动转成链接/图片/视频/音频画廊或跳内容库 |
| 仅聊天模式差异 | API 直连模式无本机工具/技能；不展示需要 Agent 的能力 |

**实现文件**：`App.tsx`（流生命周期、恢复、侧会话注入队列）、`ChatPage.tsx`、`MessageBubble.tsx`、`QuestionCards.tsx`、`RunRecovery.tsx`、`BrushEntry.tsx`、`SideSessionPanel.tsx`、`ArtifactGallery.tsx`、`lib/api.ts`、`lib/side-session.ts`、`lib/store.ts`、`lib/linkifyOutputs.ts`、`lib/artifacts.ts`。

**关键接口**：

| 接口 | 用途 |
|---|---|
| `POST /api/chat/stream` | 发起一轮流式对话（SSE） |
| `GET /api/chat/jobs/{turn_id}/stream` | 恢复/尾随某轮任务事件流 |
| `GET /api/chat/jobs/{turn_id}` | 查询任务状态/快照 |
| `GET /api/chat/last/{session_id}` | 取会话最后一轮结果 |
| `POST /api/chat/stop` | 停止生成并释放会话锁 |
| `POST /api/chat/question/answer`、`POST /api/chat/question/status` | 回答/查询 Agent 问题 |
| `POST /api/upload`、`POST /api/upload/local`、`GET /api/upload/limits` | 上传/大文件收件箱/大小上限 |
| `DELETE /api/session/{session_key}` | 删除服务端会话绑定 |

### 1.4 技能库（Skills）

| 能力 | 说明 |
|---|---|
| 技能浏览 | 线上实测共 **118 个技能**；分发现 / 策划 / 制作 / 发布 / 归因 / 通用六层 |
| 搜索 | 按技能名、描述、展示名过滤 |
| 技能卡片 | 图标 + 展示名 + 简介 + 需 API/已配置标记 |
| 技能详情抽屉 | 技能说明文档（Markdown）、API 配置区、运行区、运行结果 |
| API 配置 | 按技能声明的环境变量保存密钥（保存到项目 `.env`，不显示明文） |
| 就地运行 | 输入内容调用 `/api/skill` 执行技能并显示结果 |

**实现**：`SkillPage.tsx`、`SkillDrawer.tsx`、`lib/skillDisplayNames.ts`、`web/app.py`（`/api/skills`、`/api/skill/{name}`、`/api/skill`、`/api/env`）。

### 1.5 热点雷达（Trends）

| 能力 | 说明 |
|---|---|
| 多数据源 | 线上实测 6 个来源：微博、抖音、知乎、B站、百度、头条；数据源 chip 多选 |
| 热榜列表 | 按来源分栏；序号、标题、热度；采集时间与缓存状态；收藏选题、做成内容 |
| 刷新 | 重新拉取数据源与热榜 |
| 收藏选题 | 写入选题库（`POST /api/ideas`，状态待做，带来源/链接） |
| 做成内容 | 新建会话并发送带选题的创作指令 |
| 数据源管理 | 弹窗列出已配置来源；可新增 RSS/Atom、HTTP 接口、Python 脚本来源；可启停/删除自定义来源；高级项（刷新间隔、请求头 JSON、GET/POST、POST body） |
| 远程限制 | 线上远程访问时管理弹窗提示「数据源管理仅允许本机操作」 |

**实现**：`TrendsPage.tsx`、`TrendSourcesDialog.tsx`、`lib/trendValidation.ts`、`web/app.py`（`/api/trends/sources`、`/api/trends`、`/api/trends/manage`）。

### 1.6 选题库（Ideas）

| 能力 | 说明 |
|---|---|
| 看板 | 待做 / 进行中 / 已完成三栏 |
| 新建/编辑/删除 | 表单含选题标题、备注/角度、来源、原始来源链接（校验 URL）、状态 |
| 推进状态 | 待做 → 进行中 → 已完成 → 待做 循环 |
| 做内容 | 以选题标题发起对话并跳转对话页 |
| 排期 | 以选题创建今天的内容日历条目（状态 `idea`） |
| 来源链接 | 校验 http/https 后显示「查看原文 ↗」 |

**实现**：`IdeasPage.tsx`、`web/app.py`（`/api/ideas` 的 GET/POST/PUT/DELETE）。

### 1.7 爆款拆解（Breakdown）

| 能力 | 说明 |
|---|---|
| 粘贴拆解 | 粘贴对标/爆款内容，AI 按 6 部分输出：一句话概括、钩子拆解、结构套路、为什么会火、可复制模板、结合画像可做的 3 个选题 |
| 存入选题库 | 将拆解结果保存为选题（来源：爆款拆解） |
| 清空 | 清空输入与结果 |

**实现**：`BreakdownPage.tsx`，调用 `runAgent`（`POST /api/chat` 一次性执行）与 `createIdea`。

### 1.8 内容日历（Calendar）

| 能力 | 说明 |
|---|---|
| 月历 | 42 格（周一开头）；上月/本月/下月；今天高亮 |
| 视图筛选 | 全部 / 内容 / 活动；图例（选题、草稿、待发、已发、平台活动） |
| 内容条目 | 标题、日期、时间、平台、状态（idea/draft/scheduled/published）、备注 |
| 平台活动 | 标题、开始日期、结束日期、活动类型（节日/电商/平台活动/行业）、关联平台、备注 |
| 当天详情 | 超过 3 条折叠「+N 更多」，点开当天全部条目弹窗 |
| 日历建议 | 后端 `/api/schedule/context?days=14` 提供建议，可关闭 |
| 增删改 | 新建/编辑/删除条目 |

**实现**：`CalendarPage.tsx`、`web/app.py`（`/api/schedule` GET/POST/PUT/DELETE、`/api/schedule/context`）。

### 1.9 内容库（Outputs）

| 能力 | 说明 |
|---|---|
| 项目归档 | 按 `outputs/` 顶层项目目录展示项目卡片（展示 `meta`：标题、平台、状态、类型、标签、封面、交付物等） |
| 目录浏览 | 支持进入子文件夹、面包屑返回、文件计数、刷新 |
| 分类筛选 | 全部 / 图片 / 视频 / 音频 / 文档 |
| 成品 / 素材分区 | 项目根下按 `meta.deliverablePaths` 区分「成品」与「素材 / 过程文件」 |
| 文件预览 | 图片、视频、音频、Markdown/文本、HTML 卡片（iframe 沙箱） |
| 删除 | 删除项目或文件（不可恢复） |
| 对话跳转 | 对话中 `#/outputs/<path>` 跳转并打开目标目录/文件 |
| 归档下载 | 支持 `/api/artifacts/archive` 生成 ZIP 包 |

**实现**：`OutputsPage.tsx`、`ArtifactGallery.tsx`、`web/app.py`（`/api/outputs`、`/api/output/{path}`、`/api/media/{path}`、`DELETE /api/output/{path}`、`/api/artifacts/archive`）。

### 1.10 发布中心（Publishing）

发布中心支持「自动发布」与「人工审核发布」两种模式，由 `/api/publishing-policy` 控制默认与可用模式。

**自动发布（`PublishPage.tsx`）**

| 能力 | 说明 |
|---|---|
| 内容编辑 | 标题、正文（母版）、话题标签、发布平台（10 平台）、媒体附件（从内容库选） |
| 平台规则 | 各平台标题/正文字数限制与提示（小红书、抖音、快手、视频号、知乎、掘金、B站、今日头条、公众号、推特 X） |
| AI 一键适配 | 使用流式 Agent 把母版改写成各平台版本（可停止/编辑） |
| 发布前预检 | 调用审核 Agent + 人设一致性检查（如有选择画像） |
| 存草稿并排期 | 写入内容日历（草稿状态） |
| 一键发布 | 二次确认；按平台调用发布接口；支持异步状态轮询；抖音触发短信验证时弹出验证码输入 |
| 存草稿模式 | 仅对声明 draft 能力的平台（今日头条）生效 |
| 草稿自动保存 | 任何修改自动写入 `easel_publish_draft` |

**人工审核发布（`ManualPublishPage.tsx`）**

| 能力 | 说明 |
|---|---|
| 内容编辑 | 标题、正文母版、话题标签、目标平台（10 平台）、媒体素材选择 |
| AI 排版 / 适配 | 按平台流式生成排版版本（可停止/重新生成） |
| AI 辅助检查 | 审核 Agent + 人设一致性检查 |
| 逐平台审核 | 每平台独立预览、字数提示、编辑、**人工审核勾选**；修改后需重新审核 |
| 复制 / 导出 | 复制标题/正文/全文；公众号支持复制富文本排版；导出稿件与素材 ZIP |
| 官方发布页 | 审核后显示官方发布页链接，由用户亲自提交 |
| 回填链接 | 粘贴 HTTPS 作品链接 → 记录到内容日历（状态已发；不自动验证平台） |
| 草稿排期 | 存草稿并加入今天日历 |

**实现**：`PublishingPage.tsx`、`PublishPage.tsx`、`ManualPublishPage.tsx`、`lib/store.ts`（`easel_publish_draft`）、`web/app.py`（`/api/publishing-policy`、`/api/publish/{platform}`、`/api/publish/{platform}/status`、`/api/publish/{platform}/sms`、`/api/manual-publish/{platform}/export`）。

### 1.11 账号（Accounts）

| 能力 | 说明 |
|---|---|
| 平台列表 | 10 个平台：小红书、快手、微信视频号、知乎、掘金、推特 X、B站、抖音、今日头条、微信公众号 |
| 登录方式 | 扫码登录 / 浏览器窗口登录（`/api/login/{platform}` 与状态轮询）；短信验证码；公众号 AppID/AppSecret 凭证配置 |
| 登录态校验 | whoami 校验（浏览器后端）、本地缓存（localStorage）与自动自愈 |
| 登录状态 | 登录态保存在本地 profile；支持退出登录 |
| 登录状态缓存 | `getWhoamiCache` / `verifyStale` 减少重复校验延迟 |

**实现**：`AccountsPage.tsx`、`lib/whoami.ts`、`web/app.py`（`/api/accounts`、`/api/login/{platform}`、`/api/login/{platform}/status`、`/api/login/{platform}/sms`、`/api/accounts/{platform}/credentials`、`/api/accounts/{platform}/whoami`、`/api/logout/{platform}`）。

### 1.12 画像（Profile）

| 能力 | 说明 |
|---|---|
| 画像列表 | 展示所有画像；当前对话使用的画像标记；切换画像 / 使用通用模式 |
| 新建画像 | 完整四步向导（基础信息 / 社媒链接 / 运营意图 / 偏好与红线） |
| 六维文件 | `identity.md` 身份定位、`style.md` 内容风格、`audience.md` 目标受众、`platforms.md` 平台运营、`preferences.md` 偏好与红线、`memory.md` 经验沉淀；支持查看/编辑/保存 |
| 画像增强 | 创建画像后调用 `POST /api/profile/build` 异步生成基线 + AI 后台增强；轮询 `/api/profile/build/status/{name}` |
| 公众号数据更新 | 可从公众号数据更新画像（需已登录公众号） |
| 删除画像 | 删除六维文件；影响当前对话使用状态 |

**实现**：`ProfilePage.tsx`、`OnboardingWizard.tsx`、`web/app.py`（`/api/personas`、`/api/persona/{name}`、`/api/persona/{name}/files`、`PUT /api/persona/{name}/file`、`DELETE /api/persona/{name}`、`/api/profile/build`、`/api/profile/build/status/{name}`）。

### 1.13 设置（Settings）

| 分区 | 能力 |
|---|---|
| 模型配置 · 六通道 | 对话与脚本、语音转写、配音、生图、视频、音乐；按供应商配置 Base URL/模型/API Key；保存到 `.env`；拉取模型列表；通道自测；状态 pill；草稿行增删与主/备标记 |
| 对话与脚本 · Agent 底座 | 6 种执行引擎：仅聊天模式、DeepSeek Harness、OpenCode、Codex、Hermes、通用 ACP；显示安装状态；模型覆盖（留空用原生默认）；拉取原生模型列表；保存底座；重新读取；Codex 专属：推理强度、沙箱（workspace-write/read-only）、永久授权开关、Codex 登录/退出/连接状态/测试连接 |
| 环境安装 | 11 个工具分组（视频产线套件 / 发布链 / 常用库）：Node、ffmpeg、Python、faster-whisper、Whisper large-v3 模型、画板模板依赖（Remotion）、Chrome Headless Shell、biliup、Playwright Chromium、Chrome for Testing、常用 Python 库；单项/整组/全部安装与重装；任务进度轮询；本机 Remotion 工程选择 |
| 更多设置 | 网络代理（`EASEL_PROXY`）保存/清除，立即生效无需重启；通用设置预留；当前源码还包含「部署面板」（拉取更新、重启、回滚、日志） |
| 自动化（当前源码 SubNav） | 定时任务：类型（每日选题流水线、热点扫描、写作评估、进度巡检、计划安排、自定义任务）、执行时间（每天/每周/固定间隔/Cron）、画像/平台/选题数/评分阈值/草稿数配置、通知渠道（企业微信/飞书/钉钉/Telegram/Slack/通用 Webhook）、启用/立即运行/运行记录与日志 |

**实现**：`SettingsPanel.tsx`、`HarnessSettings.tsx`、`EnvBoard.tsx`、`RemotionProject.tsx`、`AutomationPage.tsx`、`DeployPanel.tsx`、`web/app.py` 相关 `/api/settings/*`、`/api/env/*`、`/api/automation/*`、`/api/deploy/*` 接口。

---

## 2. 核心实现逻辑

### 2.1 总体架构

```
React Web UI (web/frontend)
        │  fetch/SSE (同源 /api/*)
        ▼
FastAPI (web/app.py)
  ├─ 会话/任务：SSE 事件流、job 重放、run_store (SQLite)
  ├─ 领域 API：personas / ideas / schedule / trends / outputs / accounts / skills / publish / settings
  └─ Harness Adapter (easel/harnesses)
        ├─ ACPAdapter ── dsh --profile acp（DeepSeek Harness） / opencode acp / hermes acp / 通用 ACP
        ├─ CodexAdapter ── codex app-server（原生 JSON-RPC）
        └─ Direct API ── 仅聊天模式（模型 API 直连）
        │
        ▼
本地文件系统：outputs/（项目产物与 meta）、.env（模型/代理配置）、outputs/_harness/config.json（底座选择）
浏览器 localStorage：会话草稿、发布草稿、主题、引导标记、分析缓存
```

### 2.2 对话与流式任务生命周期

1. **发送**：`ChatPage` → `App.startStream` → `streamChat`（`POST /api/chat/stream`，SSE）。
2. **事件**：后端输出 content/thinking/status/question/done/error 等事件；前端通过打字机泵分批展示（12ms tick），流结束后才落盘最终消息，避免截断。
3. **断线/刷新恢复**：
   - 每轮生成 `turnId`，写入 `pendingTurnId` 与 `sessionStorage.easel_pending_turn:<sessionId>`；
   - 后端持久化 job 事件日志；前端断线时 `streamChat` 携带 `eventId` 自动重连补发遗漏事件；
   - 刷新页面后 `resumePendingTurn` 从事件日志重放；若事件日志消失则读 `/api/chat/last/{session_id}` 取最终快照；
   - 只有用户明确「重试」才会再次发送；断线本身不自动重发提示词，避免重复工具副作用。
4. **停止**：`stopChat` 调用 `/api/chat/stop`，等待后端清理并释放会话锁；前端保留已收到内容并标记「已停止」。
5. **问答**：Agent 通过 `ask_user` 产生问题（`QuestionCards`），POST `/api/chat/question/answer`；问题状态通过 `/api/chat/question/status` 校验/清理。
6. **会话存储**：会话列表与消息保存在浏览器 localStorage（`easel_sessions` 最大 100 条）；服务端仅持久化原生会话绑定与任务账本；跨标签通过 `BroadcastChannel('easel-session')` 协商会话占用，防止并发写。
7. **旁路会话**：
   - 派生：将主会话最近 N 轮（5/10/20/全部）拼成首条交接消息（`seed`），新建带 `parentSessionId` 的本地会话；
   - 带回：`SideSessionPanel` 将旁路结论整理成草稿，确认后写入主会话 `pendingInjections`；
   - 送达：主会话下一次用户消息自动消费队列，以 `injectedFrom` 展示来源，并把注入块前置拼进发往后端的 payload（`agentContent` 固化，重试可复现）。

### 2.3 Agent Harness 适配层

| 执行引擎 | 接入方式 | 认证/配置 | 说明 |
|---|---|---|---|
| 仅聊天模式（`api`） | 模型 API 直连 | `.env` 中 `EASEL_DIRECT_API_*` | 无本机工具/技能；可写作、问答、分析 |
| DeepSeek Harness（`deepseek`） | `dsh --profile acp`，ACP v1 stdio JSON-RPC | dsh 原生设置（`dsh web → 设置 → 模型`），Easel 不迁移密钥 | 支持 `session/resume`（非旧 `session/load`）；配置改动下一轮生效；支持 `session/set_config_option` 模型覆盖（需传合法模型值） |
| OpenCode（`opencode`） | `opencode acp` | `opencode auth login` | 原生权限策略经 ACP 权限桥交由 Web 确认 |
| Codex（`codex`） | `codex app-server` 原生 RPC | `codex login` / 原生配置 | 默认 workspace-write 沙箱；可设推理强度、只读/工作区写入、永久通过普通授权 |
| Hermes（`hermes`） | `hermes --profile easel acp` | Hermes `easel` profile | 认证由 Hermes 管理；技能通过 `hermes_skills` 同步 |
| 通用 ACP（`acp`） | 管理员配置 `acp.json` argv | 由对应 Agent 原生管理 | 不通过 Web 输入任意命令 |

**适配层关键机制**：
- ACP 适配器使用私有 stdio JSON-RPC（单行消息 UTF-8 上限 64 MiB）；单连接最多 64 个未完成客户端请求。
- 会话进程池：连续追问复用进程/原生会话；空闲 5 分钟回收，最多 8 个空闲进程；显式停止、超时、协议错误、配置变更、删除对话或服务关闭会回收对应进程。
- 原生会话续接：按底座保存原生 session id；服务重启后续接同一原生会话（DeepSeek Harness 使用 `session/resume`）。
- 权限确认：ACP 权限请求桥接到 Web 端由用户逐次允许/拒绝；不自动批准工具权限；Codex 可配置「永久通过授权」但仅限普通读取/搜索/工作区写入，sudo/删除/系统修改仍需确认。
- 技能注入：所有引擎通过消息前缀加载 `agents/workspace/` 下的身份、业务规则与技能说明（`harness_instructions`），注入当前引擎与运行时路径。
- Web 断线/关闭不取消后台 Agent 任务；通过 job 事件日志与恢复接口取回结果。

### 2.4 技能与画像数据

- 技能：`skills/builtin/` 存放内置技能（`SKILL.md` + 脚本/资源），`skills/shared/` 为跨技能共享层；`/api/skills` 读取技能元数据（名称、描述、层、是否需要 API、是否已配置）；技能运行调用 `/api/skill`，需 API 的技能通过 `/api/env` 写入项目 `.env`。
- 画像：每个画像由六个 Markdown 文件组成（身份定位、内容风格、目标受众、平台运营、偏好与红线、经验沉淀）；新建通过 `/api/profile/build` 写入基线并后台 AI 增强；对话创建时绑定当前画像名（`session.persona`），并随请求传给后端/技能提示。

### 2.5 产物与内容库逻辑

- Agent 工具将产物写入 `outputs/<项目目录>/`，常见包含 `meta.json`、正文 Markdown/卡片/媒体文件等。
- `GET /api/outputs` 返回递归目录树（目录/文件、类型、大小、mtime、顶层项目 `meta`）；内容库页面根据 `meta` 展示项目卡片、标签、状态、封面、交付物分区。
- 预览：文本经 `/api/output/{path}` 读取；媒体经 `/api/media/{path}` 访问；HTML 卡片用沙箱 iframe（允许脚本与剪贴板写入，不给 same-origin）；压缩包含 ZIP 归档接口。
- 对话正文经 `linkifyOutputs` 把裸 `outputs/...` 路径转成可打开链接或画廊；`#/outputs/<path>` 跳内容库路径。

### 2.6 发布、账号与排期逻辑

- **发布策略**：`GET /api/publishing-policy` 返回 `mode` 与 `automaticSubmission`；如管理员禁用自动发布，只提供人工审核路径。
- **自动发布**：按平台适配 → 预检 → 可加媒体/草稿 → 二次确认 → 逐平台调用 `/api/publish/{platform}`；抖音异步轮询 `/api/publish/{platform}/status`，风控触发短信验证时调用 `/api/publish/{platform}/sms` 提交验证码；今日头条可走草稿模式（`draft: true`）；B站无自动发布，需复制或终端 biliup。
- **人工审核发布**：AI 排版生成各平台正文 → 用户逐平台预览/编辑并勾选「已人工审核」（审核与当前内容快照绑定，修改后需重审）→ 复制标题/正文/全文、公众号富文本复制、导出稿件素材 ZIP、打开官方发布页；发布后回填 HTTPS 链接，记录到内容日历状态 `published`；不自动校验平台结果。
- **账号**：`/api/accounts` 返回支持平台；扫码/窗口登录由浏览器自动化后端执行（登录状态保存在本地 profile）；公众号用 AppID/AppSecret 凭证（`/api/accounts/wechat-oa/credentials`）；whoami 用于校验昵称/头像/登录态；退出调用 `/api/logout/{platform}`。
- **排期**：`/api/schedule` CRUD；条目 `kind` 为 `content` 或 `event`；`status` 为 `idea/draft/scheduled/published`；`source` 记录 `manual/chat/publish-page/scheduler`；日历建议来自 `/api/schedule/context`。

### 2.7 设置与环境逻辑

- 模型六通道配置写入项目根 `.env`（保存后生效）；`/api/settings/models` 读取脱敏配置；`/api/settings/models/available` 拉取可用模型；`/api/settings/models/selftest` 自测。
- 执行引擎选择保存到 `outputs/_harness/config.json`；Easel 不写入/迁移原生 CLI 凭证；切换底座需结束或停止运行中任务，旧对话保留在原底座不迁移历史。
- 环境工具状态由 `/api/env/tools` 体检；安装为后台任务（`/api/env/install` + `/api/env/job/{job_id}` 轮询）；Remotion 工程目录另行管理（`/api/env/remotion`）。
- 代理配置（`EASEL_PROXY`）通过 `/api/settings/proxy` 读写，立即生效无需重启。
- 当前源码设置还包含部署面板（`/api/deploy/*`）：状态、检查更新、拉取更新并重启、重启、回滚、查看服务日志。
- 当前源码 SubNav 包含「自动化」页：定时任务 CRUD、启停、立即运行、运行记录（排队/运行/成功/失败/超时/取消）、任务类型（每日选题流水线、热点扫描、写作评估、进度巡检、计划安排、自定义任务）、时间规则（每天/每周/固定间隔/Cron）、通知与 Webhook 配置；调度 sidecar 心跳状态检查。

---

## 3. 线上验证记录（2026-12-30 ~ 2026-12-31）

> 说明：以下记录来自线上测试实例（`http://81.70.62.157:17860/`）的真实浏览器操作；未记录任何账号密码。验证期间未修改持久化配置（除排查过程中临时测试模型覆盖 `auto` 后已恢复为空）；未登录真实社媒账号、未执行真实发布、未安装环境工具。

### 3.1 访问与认证

| 项目 | 结果 |
|---|---|
| Nginx Basic Auth | 响应头 `WWW-Authenticate: Basic realm="Easel Restricted"`，全站路径（含 `/api/*`）受保护 |
| 浏览器认证 | 通过测试账号认证后访问正常；认证后应使用**不含凭据的 URL** 访问 |
| 关键排查 | 用 `http://user:pass@host/` 访问虽然能通过认证，但 Chromium 会拒绝页面内相对路径 `fetch('/api/...')`（`Request cannot be constructed from a URL that includes credentials`），导致所有接口加载失败；改用不带凭据 URL（复用已缓存 Basic Auth）后接口全部恢复 |
| 接口状态 | `/api/status` 200：`gateway=true`、`transport=deepseek`、`runtime=deepseek`、`skills=118`；`/api/settings/bootstrap` 200：`modelConfigured=true`、`runtime=deepseek`；`/api/settings/harness` 200：`runtime=deepseek`、`models.deepseek=""`、`agents` 列表完整 |

### 3.2 页面/模块逐项走查

| 页面 | 线上实测结果 |
|---|---|
| 工作台 | 首次弹出「欢迎使用 Easel」画像引导（可选择通用模式）；问候语、6 个快捷入口、4 个统计卡（0 选题/0 排期/0 项目/0/10 账号）；今日热点显示真实热搜（微博/抖音/知乎）；其余面板为空态引导；创作数据提示去账号页登录 |
| 热点雷达 | 数据源 chip 6 个（微博/抖音/知乎默认选中，B站/百度/头条）；真实热榜与采集时间；每条有收藏选题/做成内容按钮；数据源弹窗显示已配置来源与 RSS/HTTP/Python 添加表单，但提示「数据源管理仅允许本机操作」 |
| 技能库 | 共 118 个技能（发现 9 / 策划 16 等分层），当前 6 个待配置 API；搜索框可用；打开「热榜选题」详情抽屉，说明文档完整、有运行/API 配置区 |
| 对话 | 空态 4 张建议卡；「看看能做什么」能力菜单可展开（做内容/做运营、整片级、制作/发布等大量技能）；输入框支持素材/发送/停止；实际发送消息可流式返回 |
| 选题库 | 三栏看板（待做/进行中/已完成），空态与「+ 新建选题」正常 |
| 爆款拆解 | 输入框 + 开始拆解按钮正常（未实际提交生成） |
| 内容日历 | 2026 年 12 月月历，上月/本月/下月、图例、全部/内容/活动筛选正常；暂无排期 |
| 发布中心 | 自动发布/人工审核发布双模式切换正常；自动模式含 10 平台、标题/正文/标签、媒体选择、一键适配、预检、存草稿并排期、一键发布、清空与各平台预览；人工模式含 AI 排版/适配、AI 辅助检查、逐平台人工审核、复制/导出 ZIP/打开官方发布页、回填链接 |
| 内容库 | 走查初期 0 个项目；生成文案后显示 1 个项目「老街周末探店」，2 个文件；进入项目显示文档筛选、文件卡片；点击 `小红书文案.md` 打开预览抽屉，显示标题/正文/话题标签 |
| 账号 | 10 个平台卡片：小红书、快手、微信视频号、知乎、掘金、推特 X、B站、抖音、今日头条、微信公众号；全部未登录；各自「登录」按钮正常 |
| 画像 | 空态「创建你的第一个画像」+ 新建画像按钮；当前通用模式 |
| 设置 | 模型配置六通道（对话与脚本/语音转写/配音/生图/视频/音乐）；Agent 底座 DeepSeek Harness（ACP v1、模型覆盖、保存底座、重新读取）；环境安装实测就绪 **7/11**（视频产线 5/7：Node.js v24.24.0、ffmpeg 6.1.1、Python 3.12.3、Remotion 画板模板 4.0.503、Chrome Headless Shell 149 就绪；faster-whisper、Whisper large-v3 未装。发布链 2/3：Playwright Chromium / Chrome for Testing 159 就绪，biliup 未装。常用库 0/1：常用 Python 库未装）；更多设置显示代理未配置 |
| 自动化 / 部署 | **本次线上实例页面中未出现自动化入口/部署面板**（推测线上部署版本早于本地未提交改动）；当前工作区源码已包含 `AutomationPage` 与 `DeployPanel` 及对应 API，未做线上实测 |

### 3.3 真实对话与内容生成验证

1. **首次验证（配置 DeepSeek Harness 前）**：旧会话报 `no API key for provider route "deepseek-official"`；换新对话后旧会话报「DeepSeek Harness 不支持会话续接；请新建对话」（旧会话绑定已失效的原生会话，符合设计）。
2. **基础对话**：新建对话发送「你好，请用一句话介绍你能帮我做什么」→ DeepSeek Harness 流式返回：「从盯热点找选题、写文案出图做视频，到多平台排期发布、最后看数据复盘，整条社媒内容链路我都能陪你一步步做成。」（含思考过程与执行过程折叠）。
3. **中间遇到的模型路由问题**：期间曾出现 Cloudflare `qwen-3.8-27b` 每日 neuron 预算不足（`5058 > 4532`）导致 400 报错；后续恢复正常，并成功完成完整任务。
4. **完整文案生成任务（最终成功）**：
   - 新建对话，发送：「帮我写一条小红书图文笔记，主题是：周末探店（3 家藏在老街的宝藏小店）。给出标题、正文和话题标签，不需要配图，尽量简短。最后把文案保存到 outputs/ 目录下。」
   - Agent 实际执行 **25 步工具调用**（读取技能库、参考规范、写入并校验文件），流式返回：
     - 标题：**谁懂啊，老街藏了3家宝藏小店**
     - 正文：周末不想挤商圈，拐进老街晃了一下午，挖到3家……（3 家店铺描述 + 结尾）
     - 话题标签：`#周末探店 #老街探店 #宝藏小店 #周末去哪儿 #小众店铺`
     - 明确提示已保存到 `outputs/老街周末探店/小红书文案.md`
5. **产物落盘与内容库验证**：
   - `GET /api/outputs` 返回项目 `老街周末探店`：`小红书文案.md`（541 字节）、`meta.json`（882 字节），共 2 个文件。
   - 内容库页面显示 1 个项目 → 进入后显示 2 个文件 → 文档筛选正常 → 打开 `小红书文案.md` 预览抽屉显示完整标题、正文、话题标签。

### 3.4 已验证 / 未验证边界

**已验证**：Basic Auth 访问方式与接口恢复；工作台数据加载；热点雷达真实热搜；118 技能列表与技能详情抽屉；设置模型/环境/代理状态读取；DeepSeek Harness 真实对话；25 步工具调用；`outputs/` 落盘；内容库项目展示与文档预览。

**未验证（需有意愿/权限或避免外部副作用）**：
- 真实平台账号登录（扫码/窗口/短信/公众号凭证）与真实发布（自动发布/人工发布提交）；
- 环境工具实际安装/重装（仅查看状态与按钮）；
- 选题库/内容日历/画像的新建保存/删除等写操作（表单与界面已走查）；
- 数据源管理（远程受限「仅允许本机操作」）；
- 自动化任务/部署面板（线上页面未出现，本地源码新增未部署）；
- 118 个技能的具体执行（仅验证列表/详情/真实生成任务所用技能链路，未逐一运行全部技能）。

---

## 4. 设计/原型资产与差异说明

| 资产 | 位置 | 内容 | 与线上关系 |
|---|---|---|---|
| 设计文档 | `.zcode/plans/novice-first-ux-sketches.md` | 首次引导、新手任务清单、成品卡的界面草图与状态流程 | 设计蓝图；不含可执行代码 |
| 小白三件套原型 | `.zcode/plans/novice-first-ux-prototype.html` | 单文件 HTML：首次引导 F1-F5、任务清单、成品卡模拟 | 交互演示，使用本地 mock 数据 |
| 完整工作台原型 | `.zcode/plans/easel-workbench-prototype.html` | 单文件 HTML：全部页面能力（工作台/对话高级能力/旁路会话/热点数据源/选题看板/拆解/日历/内容库/双模式发布/账号/画像/技能/设置）+ 双主题 + 响应式 | 基于当前功能清单重组的可交互原型；30 个代表技能、AI/发布/安装为模拟；线上实测差异见下 |

**原型与线上实现的已知差异**：
1. 原型技能展示 30 个代表能力（页面已标注完整版 114/线上实测 118 个技能）；线上技能为 118 个且包含完整技能说明文档。
2. 原型为演示内置了「Easel 暖纸 / 薄荷绿办公风」双主题预设；线上当前只有浅色/深色切换（ThemeToggle）。
3. 原型中 AI 生成、发布、扫码/凭证登录、环境安装、数据源管理等均为本地模拟交互；线上已实测真实对话/工具调用/落盘，但平台登录/发布/环境安装等会改变外部状态，未实际执行。
4. 原型未实现自动化任务/部署面板（当前本地源码新增，线上未出现入口）。
5. 原型环境工具名称为示意；线上实际 11 项为 Node.js、ffmpeg、Python、faster-whisper、Whisper large-v3 模型、画板模板依赖、Chrome Headless Shell、biliup、Playwright Chromium、Chrome for Testing、常用 Python 库。

---

## 5. 维护与使用提示

1. **访问线上实例**：先完成 Nginx Basic Auth 认证，并使用**不带账号密码的 URL** 打开页面；不要把 Basic Auth 凭据拼入页面 URL，否则页面内 `/api/*` 请求会被 Chromium 拒绝。
2. **DeepSeek Harness 模型配置**：模型与 API Key 在 dsh 原生设置（`dsh web → 设置 → 模型`）里维护；Easel 固定启动 `dsh --profile acp`，模型配置需作用于该 profile（或使用 Easel 设置里的「模型覆盖」并填写 dsh 接受的有效模型值；`auto` 不是合法配置项，会导致协议参数错误）。
3. **切换底座**：需先停止运行中任务；保存底座后请新建对话，旧对话保留在原底座且不迁移历史。
4. **故障恢复**：刷新页面后若上一轮中断，会出现恢复入口（重放事件日志或读取快照）；服务重启/断线不会自动重发提示词，避免重复执行带副作用的工具。
5. **文档维护**：若新增页面/技能/API，请同步更新本文件第 1、2 节；线上验证记录按日期追加（建议保留「已验证 / 未验证」边界说明）。

---

## 附：关键源码与文档索引

- 前端入口与页面状态：`web/frontend/src/App.tsx`
- 侧栏与导航：`web/frontend/src/components/Sidebar.tsx`、`SubNav.tsx`
- 页面组件：`DashboardPage.tsx`、`ChatPage.tsx`、`SideSessionPanel.tsx`、`Sidebar`、`SkillPage.tsx`、`SkillDrawer.tsx`、`TrendsPage.tsx`、`TrendSourcesDialog.tsx`、`IdeasPage.tsx`、`BreakdownPage.tsx`、`CalendarPage.tsx`、`OutputsPage.tsx`、`PublishingPage.tsx`、`PublishPage.tsx`、`ManualPublishPage.tsx`、`AccountsPage.tsx`、`ProfilePage.tsx`、`OnboardingWizard.tsx`、`SettingsPanel.tsx`、`HarnessSettings.tsx`、`EnvBoard.tsx`、`AutomationPage.tsx`、`DeployPanel.tsx`
- 前端 API/数据：`web/frontend/src/lib/api.ts`、`store.ts`、`side-session.ts`、`artifacts.ts`、`linkifyOutputs.ts`、`personas.ts`、`whoami.ts`、`capabilityMenu.ts`
- 后端主服务：`web/app.py`（路由总览见下）
- Harness 适配层：`easel/harnesses/*`（`acp.py`、`deepseek.py`、`codex.py`、`hermes.py`、`manager.py`、`store.py`、`workspace.py`、`permissions.py` 等）
- 任务账本：`easel/run_store.py`、`docs/agent-run-store.md`
- Harness 接入说明：`docs/agent-harnesses.md`
- 技能规范与清单：`docs/SKILL-SPEC.md`、`docs/skill-function-mapping.md`
- 自动化调度：`easel/automation/`（`prompts.py`、`runner.py`、`schedule.py`、`scheduler.py`、`store.py`、`notify.py`）

**主要 API 分组**（`web/app.py`）：

- 页面/静态：`GET /`、`/onepage`、`/assets/*`、`/static/*`
- 状态与设置：`/api/status`、`/api/settings/bootstrap`、`/api/settings/harness*`、`/api/settings/models*`、`/api/settings/proxy`、`/api/env*`
- 画像：`/api/personas`、`/api/persona/{name}`、`/api/persona/{name}/files`、`PUT /api/persona/{name}/file`、`DELETE /api/persona/{name}`、`/api/profile/build`、`/api/profile/build/status/{name}`
- 技能：`/api/skills`、`/api/skill/{name}`、`/api/skill`
- 对话：`/api/chat/stream`、`/api/chat/jobs/*`、`/api/chat/last/{session_id}`、`/api/chat/stop`、`/api/chat/question/*`、`/api/upload*`、`DELETE /api/session/{session_key}`
- 产物：`/api/outputs`、`/api/output/{path}`、`/api/media/{path}`、`DELETE /api/output/{path}`、`/api/artifacts/archive`
- 热点/选题/日历：`/api/trends*`、`/api/ideas*`、`/api/schedule*`
- 账号与发布：`/api/accounts*`、`/api/login/*`、`/api/logout/*`、`/api/publishing-policy`、`/api/publish/*`、`/api/manual-publish/*`、`/api/analytics/*`
- 自动化/部署（当前源码）：`/api/automation/*`、`/api/deploy/*`

---

*本文档由功能盘点与线上验证记录整理归档，供后续产品设计、研发与交接使用。*
