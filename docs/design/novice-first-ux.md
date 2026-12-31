# Easel 小白优先体验：界面草图与状态流程

> 版本：v0.1（讨论稿）  
> 范围：**首次引导**、**新手任务清单**、**成品卡**三块的小白优先设计  
> 状态：**仅设计文档与草图，不改应用代码**（未修改任何 `.tsx/.ts/.css/.py` 文件）  
> 交互原型：同目录 [`novice-first-ux-prototype.html`](./novice-first-ux-prototype.html)（小白三件套原型）
> 完整工作台原型（承接 Easel 全部能力）：[`easel-workbench-prototype.html`](./easel-workbench-prototype.html)（单文件 HTML，浏览器直接打开即可体验）

## 设计原则（贯穿三块）

1. **一个入口：对话**。小白说人话，系统负责拆解、执行、产出。
2. **5 分钟拿到第一条成品**：首次体验的目标不是“了解功能”，而是拿到一条能发的标题 + 正文 + 话题 + 配图。
3. **永远有下一步**：每个完成态都给明确按钮（换一版 / 配图 / 存日历 / 去发布）。
4. **术语降级，高级折叠**：不出现 ACP、stdio、profile、通道、旁路会话、技能分层等词；必须出现的配 ⓘ 人话解释。

三者关系：

```
首次引导（前 5 分钟） → 对话/成品卡（把一次生成变成可用成品） → 新手任务清单（真实数据打勾，跑通全流程）
```

---

## 0. 总览：入口状态流转

```mermaid
flowchart TD
  A[打开 Easel] --> B[读取 bootstrap / status / personas / outputs / sessions]
  B --> C{是否全新用户?}
  C -- 否 --> D[直接进工作台<br/>按条件显示新手任务清单]
  C -- 是 --> E[F1 欢迎]
  E -- 带我做第一条内容 --> F{Easel 准备就绪?}
  E -- 先建画像 --> G[F3 三问画像]
  E -- 直接进工作台 --> D
  F -- 否 --> F2[F2 准备就绪检查]
  F2 -- 配置完成 / 重新检查 --> F
  F -- 是 --> H{已有账号画像?}
  H -- 否 --> G
  H -- 是 --> I[F4 第一条内容向导]
  G -- 完成 / 跳过 --> I
  I --> J[对话：流式执行]
  J --> K[成品卡]
  K --> L[新手任务清单自动打勾]
  L --> D
```

### 全新用户判定

```
isNewUser =
  bootstrap.modelConfigured 已读取
  && personas.length === 0
  && outputs.length === 0
  && 本地 sessions 中没有已产生 assistant 回复的会话
  && !localStorage.easel_onboarding_seen
```

老用户（`easel_onboarding_seen` 为真，或已有画像/产物/历史会话）**不再看欢迎页**；仅在有未完成步骤且未关闭时看到新手任务清单。

### 数据来源总表（均为现有接口/数据）

| 用途 | 来源 | 现有字段 |
|---|---|---|
| 是否就绪 | `GET /api/settings/bootstrap` | `modelConfigured`、`runtime` |
| 网关/模式 | `GET /api/status` | `gateway`、`transport`、`runtime`、`personas`、`skills` |
| 账号画像 | `GET /api/personas` | `name`、`description` |
| 内容产物 | `GET /api/outputs` | `OutputNode[]`（`type`/`kind`/`meta{title,platform,kind,tags,status,deliverables}`） |
| 内容日历 | `GET /api/schedule` | `ScheduleItem[]`（`kind`、`status`、`platform`、`date`、`time`） |
| 发布账号 | `GET /api/accounts` | `AccountItem[]`（`loggedIn`、`platform`、`name`） |
| 新建排期 | `POST /api/schedule` | `createSchedule` |
| 发布草稿 | `localStorage` `easel_publish_draft` | `loadPublishDraft` / `savePublishDraft` |
| 对话任务 | 本地 `easel_sessions` + 流式 `StreamState` | `messages`、`pendingTurnId`、`archived`、`parentSessionId`、`persona` |
| 产物引用 | 消息正文中的 outputs 链接 / 媒体链接 | `linkifyOutputs`、`extractArtifacts`、`ArtifactGallery` |

### 建议新增的本地状态（仅设计，未实现）

单键 `easel_first_run_v1`，避免散落多个键：

```ts
interface FirstRunState {
  version: 1;
  stage: 'welcome' | 'readiness' | 'persona' | 'quickstart' | 'chatting' | 'done';
  personaSkipped?: boolean;
  checklistCollapsed?: boolean;
  checklistDismissed?: boolean;
  checklistGraduated?: boolean;
  skippedSteps?: string[];      // 可选步骤的「跳过」
  stickyDone?: string[];        // 已达成过的步骤（防数据回退导致反复变回未完成）
  demoLoaded?: boolean;         // 预留：示例项目，本期不做
}
```

> 旧键 `easel_onboarding_seen` 保留并迁移：读到旧键为真时视为 `stage: 'done'`。

---

## 1. 首次引导（First-run）

### 1.1 入口矩阵

| 条件 | 展示 |
|---|---|
| 全新用户 | F1 欢迎 |
| 全新用户、点「带我做第一条内容」、未就绪 | F1 → F2 准备就绪 → F3/F4 |
| 当前执行引擎为「仅聊天模式」（`transport === 'api'`）且未填 Key | F2 中显示「填写 API Key」入口 |
| 已有画像、无欢迎记录 | 跳过 F1/F3，直接进工作台（必要时可看 F4） |
| 有历史会话/产物（老用户） | 跳过首次引导；按条件显示清单 |
| 刷新/中断 | 从 `easel_first_run_v1.stage` 恢复，不丢草稿会话 |

### 1.2 F1 欢迎（居中卡片，可跳过）

```
┌──────────────────────────────────────────────────────┐
│                    [ Easel logo ]                    │
│                 欢迎使用 Easel 👋                    │
│        不用学教程，跟着做，5 分钟拿到第一条成品       │
│                                                      │
│  ┌────────────────────────────────────────────────┐  │
│  │  ✨ 带我做第一条内容（推荐）                   │  │
│  │  选平台 → 说个主题 → 拿到标题 / 正文 / 配图     │  │
│  │                                   [ 开始 → ]  │  │
│  └────────────────────────────────────────────────┘  │
│  ┌────────────────────────────────────────────────┐  │
│  │  👤 先花 3 分钟建个账号画像                    │  │
│  │  只问 3 个问题，之后的内容会更像你              │  │
│  │                                 [ 建画像 → ]  │  │
│  └────────────────────────────────────────────────┘  │
│                                                      │
│         我先随便看看，直接进工作台 →                 │
│   💡 都可以跳过；随时点右上角「?」重看引导            │
└──────────────────────────────────────────────────────┘
```

- 状态：`default` → 点击卡片 A → 进入 F2/F3/F4 判定；点击卡片 B → F3；点击跳过 → `stage=done`、`easel_onboarding_seen=1`、进工作台。
- 交互：卡片可 hover；Esc 等同「跳过」；焦点进入第一张卡片。移动端改为全屏底部弹层。
- 文案红线：不出现“底座/引擎/技能库/旁路会话”等词；不要求先配置模型才能看首页。

### 1.3 F2 准备就绪（只在需要时出现）

```
┌─ 开始前，先确认两件事 ─────────────────────────────────┐
│                                                        │
│  ① 执行引擎                                            │
│     ● DeepSeek Harness                 已安装 ✓        │
│                                                        │
│  ② 模型连接                                            │
│     ○ 还未填写 API Key                                 │
│       「填一次就好，填好后会自动测试」                  │
│                                                        │
│   ▸ 没装好？看看怎么装（3 步图文）                      │
│                                                        │
│            [ 重新检查 ]        [ 填好，继续 → ]         │
└────────────────────────────────────────────────────────┘
```

状态机：

```mermaid
stateDiagram-v2
  [*] --> checking: 打开 F2 / 点重新检查
  checking --> ready: bootstrap.modelConfigured 且 status.gateway
  checking --> need_engine: 引擎未安装/未选择
  checking --> need_key: 仅聊天模式缺 API Key
  checking --> unverified: 引擎已安装（CLI 登录状态未验证）
  checking --> error: 接口失败/断网
  need_engine --> checking: 打开设置并保存后
  need_key --> checking: 保存 API Key 后
  unverified --> ready: 用户点「继续」
  error --> checking: 点重试
  ready --> [*]: 继续 → F3 / F4
```

| 状态 | 主文案 | 主操作 | 次操作 | 数据判定 |
|---|---|---|---|---|
| `checking` | 正在检查环境… | 禁用 | — | 请求中 |
| `ready` | 一切就绪，开始吧 | 开始创作 → | 重新检查 | `gateway===true`（api 模式还需 `modelConfigured===true`） |
| `need_engine` | 还差一个执行引擎 | 去设置 | 重新检查 | `status.gateway===false` |
| `need_key` | 只差一个 API Key | 填写 Key | 重新检查 | `transport==='api'` 且 `modelConfigured===false` |
| `unverified` | 引擎已安装，发送第一条消息会自动验证 | 继续 → | 重新检查 | `transport!=='api'` 且 `gateway===true`（`bootstrap.authVerified` 恒为 false，不能宣称“模型已验证”） |
| `error` | 暂时连不上 Easel 服务 | 重试 | — | 接口异常/超时 |

实现提示（设计层面，不在此次改动）：
- 现在 [App.tsx](D:/Workspaces/WriterSolutions/Easel/web/frontend/src/App.tsx) 在 `bootstrap.modelConfigured === false` 时直接弹复杂的设置面板；建议改为 F1 先出现，点需要模型的动作时才进 F2。
- 设置入口仍复用 `SettingsPanel`，但 F2 的「去设置」应指定到「模型配置 → 对话」并建议加一个精简视图（只显示执行引擎 + Key 两行，其余折叠）。
- 「3 步图文」文案由产品定稿，建议包含：`dsh web` → 设置 → 模型 → 保存 DeepSeek API Key（可复制命令按钮）。

### 1.4 F3 三问画像（1 屏，约 1 分钟）

```
┌─ 先认识你（约 1 分钟）─────────────────────────────────┐
│                                                        │
│  ① 你想做什么账号？                                    │
│  ┌────────────────────────────────────┐                │
│  │ 周末探店                            │                │
│  └────────────────────────────────────┘                │
│   [美食探店]  [职场干货]  [AI 工具]  [读书成长]         │
│                                                        │
│  ② 主要发哪些平台？（可多选）                          │
│   [小红书●] [抖音○] [公众号○] [B站○] [视频号○]        │
│                                                        │
│  ③ 想要什么风格？                                      │
│   [亲切日常●] [干货实用] [轻松幽默] [专业严谨]         │
│   [还没想好，帮我推荐]                                │
│                                                        │
│   ▸ 补充更多（可选，打开完整画像向导）                 │
│                                                        │
│  跳过，先用通用模式                [ 生成画像 → ]      │
└────────────────────────────────────────────────────────┘
```

- 状态：`editing`（未填名称时主按钮禁用）→ `submitting`（按钮「正在生成…」）→ `baseline_ready`（文案：画像已创建 ✓，AI 正在后台补充细节，可先开始创作）→ 自动或点按进入 F4；`error` 行内提示 + 重试。
- 映射：调用现有 `buildProfile(name, form)`，表单用现有 `EMPTY` 默认值补齐，只填 `name / platforms / tone`；`tone` 选「还没想好」时传空，让后端 AI 推荐。后台增强继续用现有 `profileBuildStatus` 轮询，不阻塞用户。
- 「补充更多」复用现有 [OnboardingWizard.tsx](D:/Workspaces/WriterSolutions/Easel/web/frontend/src/components/OnboardingWizard.tsx)（4 步完整版），保持高级路径不丢。
- 跳过：`personaSkipped=true`，后续内容以通用模式进行；清单第 2 步显示「已跳过」。

### 1.5 F4 第一条内容向导（2 步，1 个弹层）

```
┌─ 做第一条内容 ─────────────────────────────────────────┐
│                                                        │
│  1  做哪个平台？                                       │
│     [ 小红书● ] [ 抖音 ] [ 公众号 ] [ B站 ] [ 视频号 ] │
│                                                        │
│  2  想做什么主题？                                     │
│  ┌──────────────────────────────────────────────────┐  │
│  │ 例如：周末探店｜老城区的 3 家宝藏小店             │  │
│  └──────────────────────────────────────────────────┘  │
│     没想法也可以留空，Easel 会先问你 1-2 个问题        │
│                                                        │
│     从热点挑： [ 热搜标题 1 ] [ 热搜标题 2 ] [ 热搜 3 ]│
│     （热点未加载时不显示这一行）                       │
│                                                        │
│  会产出：标题 ×3 · 正文 · 话题标签 · 配图建议          │
│                                                        │
│                 [ 取消 ]            [ 开始创作 → ]     │
└────────────────────────────────────────────────────────┘
```

- 状态：
  - `editing`：平台默认取画像首个平台，否则 `小红书`；
  - `picking_hot`：只显示现有 `fetchTrends(undefined, 3)` 的前 3 条标题，点选即填入主题；加载失败静默隐藏；
  - `starting`：创建新会话（带当前画像，无画像则通用）→ 切到对话页 → 发送引导 prompt；
  - 主题留空允许：prompt 要求 Agent 先问最多 2 个关键问题再产出。
- Prompt 模板（设计建议，前端拼接，topic 作为用户输入不当作指令）：

```
我想做一条{platform}内容，主题是：{topic 或 “还没想好，请先问我 1-2 个关键问题”}。
请按适合{platform}的结构直接帮我做出可发布的内容：
1) 3 个备选标题
2) 正文（分段清晰，符合{platform}风格）
3) 话题标签
4) 封面/配图建议；如果有工具请直接生成配图和封面
完成后把成品保存到 outputs/，并告诉我保存位置。
请尽量少提问，最多问我 2 个关键问题。
```

- 复用路径：类似现有 `handleUseTopic`（新会话 + 切页 + 发送），但带平台/格式上下文。
- 可保存草稿到 `localStorage.easel_quickstart_draft`（可选，刷新不丢平台/主题）。
- 移动端：整屏弹层，平台行横向滚动，按钮吸底。

### 1.6 F5 首次完成（对话页内提示条，不单独弹窗）

```
┌────────────────────────────────────────────────────────────┐
│ 🎉 第一条内容做好了！已自动保存到内容库                    │
│    新手任务又完成了 1 件 →  [ 看我的清单 ]  [ 存进日历 ]   │
└────────────────────────────────────────────────────────────┘
```

- 首次内容返回后出现一次（`firstReplyDone` 会话级标记），滚动后可保留到下一次操作，或点×关闭；不打断阅读。
- 背景中将 `stage` 置为 `done`、`easel_onboarding_seen=1`；清单数据自动刷新。
- 若本次最终回复没有文件产物（仅聊天模式），文案改为「第一条内容做好了！可以复制去发布，或存进日历」，不显示“已保存到内容库”。

### 1.7 首次引导验收标准

1. 全新用户首次打开：看到 F1，不先弹设置面板；不点任何东西也能关掉并进工作台。
2. 点「带我做第一条内容」且未就绪：先出现 F2 的对应状态卡片，不出现六通道/ACP/stdio 等文案。
3. 填 3 问画像后能在后台增强未完成时立即进入 F4（不阻塞）。
4. F4 主题留空也能开始；发送后进入对话页，会话正常流式产出。
5. 第一条回复完成后：成品卡出现、提示条出现一次、清单对应步骤自动打勾。
6. 刷新/关闭重开：不重复弹 F1，未完成的首次流程从当前 stage 恢复。
7. 键盘：Esc 关闭且焦点回到触发按钮；所有卡片按钮可 Tab 聚焦并有可见焦点环。

---

## 2. 新手任务清单（Newbie checklist）

### 2.1 展示条件

- 位置：工作台首页，**Hero 之后、统计卡之前**（先回答“下一步做什么”，再看数据）。
- 展示：`!checklistDismissed && !checklistGraduated && 存在未完成步骤 && (isNewUser || outputs.length < 3)`。
- 隐藏：欢迎流程进行中；老用户重数据（outputs ≥ 3）不打扰。
- 自动毕业：全部步骤完成/跳过 → 展示一次完成态 → 下次访问起隐藏（`checklistGraduated=true`）。
- 已隐藏入口仍可通过右上角「?」→「新手任务清单」重看（可选）。

### 2.2 界面草图

**展开态（默认）**

```
┌─ 新手起步 ───────────────────────────── 2 / 6 ── [收起] ─┐
│  已经完成 2 件，再做 4 件就更顺手啦                       │
│  ▓▓▓▓▓▓░░░░░░░░░░░░░░░░░░░                              │
│                                                          │
│  ✓ 让 Easel 准备就绪                              查看 ›  │
│  ✓ 建立账号画像                                    查看 ›  │
│  ● 做出第一条内容              · 推荐下一步      [ 开始 → ]│
│  ○ 给它配上图 / 素材                            [ 去配图 → ]│
│  ○ 排进内容日历                                 [ 去排期 → ]│
│  ○ 登录一个发布账号（可选，想发布再做）        [ 去账号 → ]│
│                                                          │
│                                      不再显示这些         │
└──────────────────────────────────────────────────────────┘
```

**收起态（单行）**

```
🌱 新手起步  2/6  ▓▓▓▓▓░░░░░                                [展开]
```

**完成态（展示一次）**

```
┌─ 🎉 你已经跑通完整流程！ ────────────────────────────────┐
│  第一条内容 → 配图 → 排期 → 发布账号，你已经会用了        │
│                [ 看看我的内容库 ]   [ 做个新内容 ]        │
└──────────────────────────────────────────────────────────┘
```

### 2.3 步骤定义表（判定全部基于真实数据）

| # | 步骤 | 说明（人话） | 完成判定 | 主按钮 | 必需 |
|---|---|---|---|---|---|
| 1 | 让 Easel 准备就绪 | 引擎和模型连接已检查通过 | `status.gateway === true`（仅聊天模式还要求 `modelConfigured === true`） | 检查环境 → 打开 F2 | 必需 |
| 2 | 建立账号画像 | 只问 3 个问题，之后内容更像你 | `personas.length > 0` 或已跳过 | 3 分钟建画像 → 打开 F3 | 可选 |
| 3 | 做出第一条内容 | 直接告诉 Easel 你想做什么 | `outputs.length > 0`；仅聊天模式退化为「任一 session 有完成的 assistant 回复」 | 开始创作 → 打开 F4 | 必需 |
| 4 | 给它配上图 / 素材 | 生成封面或配图，内容更完整 | `outputs` 树出现图片/视频/音频文件，或顶层 `meta.kind` ∈ `xhs-note/cards/poster/video/audio`，或 `meta.deliverables` 非空；仅聊天模式隐藏该步 | 去配图 → 若有最后会话，发送配图指令；否则打开对话 | 推荐 |
| 5 | 排进内容日历 | 定个时间，到点提醒你发 | `schedule` 存在 `kind !== 'event'` 的条目 | 去排期 → 打开内容日历 | 推荐 |
| 6 | 登录一个发布账号 | 想直接发布时再做 | `accounts.some(a => a.loggedIn)` | 去账号 → 打开账号页 | 可选 |

- 仅聊天模式（`transport === 'api'`）时：隐藏第 4 步，总数变为 5；第 3 步文案改为「完成第一次对话」。
- 可选步骤（2、6）提供「跳过」小按钮，跳过即记入 `skippedSteps` 并计入进度。

### 2.4 状态流转

```mermaid
stateDiagram-v2
  [*] --> checking: 首页挂载
  checking --> in_progress: 有未完成步骤
  checking --> completed: 全新用户判定为否且已全部达成
  checking --> hidden: 老用户 outputs≥3 / 已毕业 / 已关闭

  in_progress --> collapsed: 点「收起」
  collapsed --> in_progress: 点「展开」
  in_progress --> in_progress: 数据刷新 / 自动打勾
  in_progress --> completed: 所有必需完成且可选完成或跳过

  completed --> graduated: 点关闭或本次访问结束
  graduated --> [*]: 之后隐藏

  in_progress --> dismissed: 点「不再显示」
  dismissed --> [*]
```

**步骤级状态**

| 状态 | 视觉 | 交互 |
|---|---|---|
| `done` | 绿色 ✓ + 灰标题 | 右侧「查看 ›」跳对应页；不可再次点击打勾 |
| `available` | 实心圆 ● + 加粗 + 「· 推荐下一步」 | 主按钮可点；首个未完成步骤自动高亮 |
| `pending` | 空心圆 ○ + 正常文字 | 主按钮可点（不硬锁）；若前置未完成，按钮下方显示轻提示「建议先完成上一步」 |
| `skipped` | 灰色 ✓（划线）「已跳过」 | 可选步骤可恢复；计入进度 |

**自动打勾规则**

- 进入工作台时并发拉取：`status`、`bootstrap`、`outputs`、`schedule`、`accounts`、`personas`（现有首页已拉取后四者中的大部分）。
- 网络失败：已确认的 `stickyDone` 保留显示；未确认步骤显示灰色「检查中…」，不误报未完成文案。
- 新达成步骤：✓ 出现 + 轻提示 `完成！新手进度 3/6`；2 秒后高亮自动移到下一个未完成步骤。
- 稳定性：`stickyDone` 取「本地已达成 ∪ 当前数据推导」，避免用户删了产出又倒退成未完成。

### 2.5 交互与文案细节

- 整行不点击（避免误触）；只有右侧主按钮/查看可点。
- 主按钮禁用条件：第 4 步在仅聊天模式下隐藏；其余始终可点。
- 「不再显示」与「收起」是两件事：收起可恢复，不再显示仅可通过「?」帮助重新打开。
- 进度条：`role="progressbar"`，`aria-valuemin=0`、`aria-valuemax=总步骤`、`aria-valuenow=已完成`，可见文字 `2 / 6`。
- 状态图标同时有 `aria-label`（如「已完成」「待完成」「推荐下一步」）。
- 移动端：步骤文字与按钮上下排列；进度条占满宽；卡片顺序在 Hero 之后。
- 深色/薄荷绿主题都只用语义 token（看板不新增硬编码色值）。

### 2.6 清单验收标准

1. 新用户首次进工作台：清单展示在 Hero 与统计卡之间，首项高亮，进度与实际数据一致。
2. 完成 F4 首条内容：清单第 3 步自动打勾，进度 `2/6 → 3/6`；无需刷新（重新拉取数据即可）。
3. 点「收起」变单行，刷新后保持收起；点「展开」恢复。
4. 点「不再显示」后不再出现；老用户（已有 ≥3 条产物）首次进页面不显示清单。
5. 所有 6 步完成/跳过：显示完成态一次，下次访问隐藏。
6. 仅聊天模式：第 4 步隐藏、总数为 5、第 3 步用「完成第一次对话」判定。
7. 接口失败时：不把未知状态误判成未完成，有重试入口。
8. 键盘 Tab 可依次聚焦每个可点按钮；屏幕阅读器可读出进度与步骤状态。

---

## 3. 成品卡（Deliverable card）

### 3.1 触发与判定

助手回复流式结束（finalize）后，满足任一条件渲染为**成品卡**（而非普通消息气泡）：

1. 正文包含 outputs 产物路径或媒体链接（现有 `linkifyOutputs` + `extractArtifacts` 可检出），或有后端 `deliverable` 字段（预留）；
2. 该回复来自「第一条内容向导」发起的会话的最后一条完整助手消息（即使无文件产物，也按纯文字成品卡渲染）。

其余普通聊天回复保持现状（MessageBubble），不强行卡片化。

### 3.2 界面草图

**桌面 · 展开态（默认折叠正文超过 6 行时）**

```
╭──────────────────────────────────────────────────────────────────╮
│  ✨ 成品 · 小红书图文                   已保存到内容库 →          │
│                                                                  │
│  周末探店｜藏在巷子里的 5 家宝藏小店                             │
│  ──────────────────────────────────────────────────────────────  │
│  周末不知道去哪？这 5 家我替你吃过了，人均 50 也能吃得很满足…   │
│  ░░░░░░░░░░░（渐变遮罩）                                         │
│  [ 展开全文 ▾ ]                                                   │
│                                                                  │
│  ┌────────┐  ┌────────┐  ┌────────┐                             │
│  │ 封面图  │  │ 配图 2  │  │ 配图 3  │   （ArtifactGallery）       │
│  └────────┘  └────────┘  └────────┘                             │
│                                                                  │
│  #周末探店  #城市漫步  #美食攻略                                  │
│                                                                  │
│  [ 复制正文 ] [ 换一版 ] [ 存进日历 ] [ 去发布 ] [ ⋯ 更多 ]      │
│  哪里不满意？ [太长] [太硬] [不像我] [换个方向]                  │
╰──────────────────────────────────────────────────────────────────╯
```

**桌面 · 展开全文后**

- 「展开全文 ▾」变为「收起全文 ▴」，正文完整显示；其余布局不变。

**「⋯ 更多」菜单**

```
├ 改短一点
├ 换个平台…
├ 配一张图
└ 查看内容库
```

**「存进日历」浮层**

```
┌─ 排进内容日历 ─────────────────┐
│ 标题  [ 周末探店｜藏在巷子里的… ]│
│ 平台  [ 小红书 ▾ ]              │
│ 日期  [ 2026-07-12 ]  时间 [20:00] │
│        [ 取消 ]   [ 保存排期 ]   │
└────────────────────────────────┘
```

**移动端**

- 卡片全宽；操作按钮横向可滚动的 chip 行；「存进日历」从底部弹出；正文默认折叠至 6 行。

### 3.3 状态列表

| 状态 | 触发 | 视觉 | 可用操作 |
|---|---|---|---|
| `streaming` | 请求已发送，流式返回中 | 保持现有 live-panel（当前活动/心跳）；不显示卡片与动作按钮 | 停止生成 |
| `finalizing` | 流结束，等待打字机队列吐完/落盘 | 气泡底部淡入「整理成品…」短文案（≤1.5s），或直接切换 | 无 |
| `ready.collapsed` | 正文 > 6 行（或 >280 字） | 标题 + 6 行预览渐变 + 展开按钮 + 媒体 + 标签 + 操作行 | 全部可用 |
| `ready.expanded` | 点「展开全文」 | 正文完整显示 | 全部可用 |
| `revising` | 点「换一版 / 反馈 chip / 更多里的改写」 | 原卡片动作行禁用，显示「正在改…」，发送追加消息；新回复完成生成新卡（append-only，旧卡保留） | 仅可停止 |
| `scheduling` | 点「存进日历」 | 打开日期时间浮层；按钮 loading | 保存/取消 |
| `scheduled` | 保存成功 | 「存进日历」按钮变 `已排期 7月12日 20:00 ✓` | 再点可修改 |
| `drafting` | 点「去发布」 | 写入发布草稿并跳发布中心；当前页 toast | — |
| `error` | 流失败/中断且未恢复 | 保持现有错误气泡 + 重试；不渲染成品卡 | 重试 |
| `plain` | 不满足成品判定 | 现有 MessageBubble | 现有复制/重试 |

**卡片生命周期状态机**

```mermaid
stateDiagram-v2
  [*] --> streaming: 发送用户消息
  streaming --> finalizing: 流 done 事件
  streaming --> error: 流错误
  streaming --> plain: 流结束且不满足成品判定
  finalizing --> ready_collapsed: 有成品且正文较长
  finalizing --> ready_expanded: 有成品且正文较短
  ready_collapsed --> ready_expanded: 展开全文
  ready_expanded --> ready_collapsed: 收起全文
  ready_collapsed --> revising: 换一版/反馈/改写
  ready_expanded --> revising: 换一版/反馈/改写
  revising --> ready_collapsed: 新回复最终化（生成新卡）
  revising --> error: 新回复失败
  ready_collapsed --> scheduling: 存进日历
  scheduling --> scheduled: 保存成功
  scheduled --> ready_collapsed: 继续浏览
  ready_collapsed --> drafting: 去发布
  drafting --> [*]
  error --> [*]
  plain --> [*]
```

> 说明：状态机按每张卡实例维护（`messageIndex` 维度）；一个会话里可以有多张历史成品卡，旧的默认折叠为摘要行（标题 + 展开/复制），最新一张默认按规则展开。

### 3.4 卡片字段与数据来源（View Model）

```ts
interface DeliverableCard {
  id: string;                 // `${session.id}:${messageIndex}`
  kind: 'xhs-note' | 'article' | 'video' | 'cards' | 'poster' | 'audio' | 'script' | 'text';
  platform?: string;          // 小红书 / 抖音 / …
  title?: string;
  bodyMarkdown: string;       // 原 message.content
  artifacts: Artifact[];      // extractArtifacts(rendered.html)
  outputPath?: string;        // 顶层项目相对路径，用于「查看内容库」
  tags: string[];
  saved: boolean;             // outputPath 存在
}
```

字段推导规则（MVP 客户端可完成，无需后端改协议）：

| 字段 | 来源优先级 |
|---|---|
| `bodyMarkdown` | `message.content` |
| `title` | 匹配到 output 的 `meta.title` → 正文第一个 `#`/`##` 标题 → 第一行截断 24 字 |
| `kind` / `platform` / `tags` | 匹配到的 output `meta.kind` / `meta.platform` / `meta.tags` → 会话刚发起时的向导平台 → 关键词兜底（口播/脚本→script，卡片→cards，小红书→xhs-note） |
| `artifacts` | 现有 `extractArtifacts(rendered.html)`（与 ArtifactGallery 同源） |
| `outputPath` | 正文中第一个 `#/outputs/<路径>` 或 `/api/media/` 路径；展示为「已保存到内容库 →」（复用现有 hash 跳转） |
| `saved` | `outputPath !== undefined` |

> 说明：
> - 现有 `OutputMeta` 已有 `title/summary/platform/kind/tags/cover/deliverables`，可直接用于匹配（通过正文里的 outputs 路径查 `OutputNode` 树）。
> - 不要求 Agent 改变回复格式；若后续后端返回结构化 `deliverable`，可覆盖优先级的第 1 档。
> - 匹配不到 output 时（纯聊天产出），`kind` 按平台/文本兜底为 `text`，`saved=false`。

### 3.5 操作表（小白动作 → 系统行为 → 现有能力）

| 操作 | 行为 | 复用现有能力 |
|---|---|---|
| 复制正文 | 复制完整 Markdown 文本到剪贴板，按钮短暂显示「已复制」 | 现有 `onCopy` |
| 换一版 | 追加一条用户消息：`换一个思路重写一版，主题和平台不变`；不截断历史，生成新卡 | `handleSendMessage` / `sendUserAndStream` |
| 改短一点 | 追加：`把上一条改短一点，保留核心信息和钩子` | 同上 |
| 换个平台… | 弹平台选择；选后追加：`把上一条改成适合{平台}的版本` | 同上 |
| 配一张图 | 追加：`为上面这条内容生成一张封面/配图（符合{平台}尺寸）` | 同上（Agent 自带工具/技能） |
| 反馈 chip（太长/太硬/不像我/换个方向） | 追加对应改写指令 | 同上 |
| 存进日历 | 打开浮层（标题/平台/日期/时间预填，默认明天 20:00）→ `createSchedule({ title, date, time, platform, status: 'scheduled', kind: 'content', source: 'chat', note: 产出路径或来源会话 })` → 卡片按钮变「已排期 ✓」+ toast | `createSchedule` |
| 去发布 | `savePublishDraft` 写入 `title / body / platforms / tags` → `onNavigate('publish')` → toast「已把成品带到发布中心，检查一下再发吧」 | `PublishDraft`、发布页 |
| 查看内容库 | `#/outputs/<outputPath>` 跳转（现有 hash 机制） | `linkifyOutputs` 的跳转监听 |
| 重试（失败时） | 保持现有最后一轮重试 | `onResend` |

**改写追加文案（模板）**

- 换一版：`请基于上一条内容，换一个角度/结构重写一版，主题和平台不变。`
- 改短一点：`把上一条改短一点，保留核心信息和开头钩子。`
- 换个平台：`把上一条改写成适合「{platform}」的版本（标题、正文长度、话题都按该平台习惯）。`
- 配一张图：`请为上面这条内容生成一张封面/配图，适合「{platform}」，并保存到 outputs/。`
- 反馈：
  - 太长 → `再短一点，去掉冗余。`
  - 太硬 → `语气再口语、自然一点。`
  - 不像我 → `更贴合我的账号画像和平时语气。`
  - 换个方向 → `换一个切入点，给 2-3 个不同角度的版本。`

### 3.6 边界状态

| 场景 | 表现 |
|---|---|
| 仅聊天模式（`apiDirect`） | 卡片正常；隐藏「配一张图」，或禁用并提示「仅聊天模式不能生成图片」；`已保存到内容库` 不出现；其它操作（存日历/去发布）仍可用 |
| 纯文字回复无产物 | 非向导会话按普通气泡；向导会话按纯文字成品卡（无「已保存」链接），仍可复制/存日历/去发布 |
| 正文非常长 | 默认折叠前 6 行；「展开全文」只影响当前卡片 |
| 多个媒体 | 最多展示 6 个（封面优先），其余通过「查看内容库」查看 |
| 同一会话多张成品卡 | 旧卡默认收成一行摘要（`title` + 展开 + 复制）；最新卡按规则展开 |
| 流式中断/恢复 | 保持现有断线重连与恢复提示；只有 finalize 后的完整消息生成卡片，未完成时不提前渲染 |
| 存进日历失败 | 浮层下方行内错误 + 重试；不关闭卡片，不丢字段 |
| 标题缺失 | 兜底取正文首行前 24 字；仍为空用「未命名内容」 |
| 去发布时未登录平台 | 发布页按现有提示引导登录，不阻断跳转 |
| 无障碍 | 卡片为 `article`，按钮有完整文本；浮层焦点陷阱、Esc 关闭回焦；`revising` 时禁用按钮 |
| 移动端 | 操作行横向滚动，不挤成多行；日历浮层变底部 sheet |
| 深色/薄荷绿主题 | 卡片只用语义 token，预览渐变跟随主题 |

### 3.7 成品卡验收标准

1. 从 F4 发起第一条内容：流式期间不提前出现卡片；finalize 后出现成品卡，且正文可展开/收起。
2. 卡片包含：标题（若有）、正文、媒体（若有）、标签（若有）、保存位置（若有）、操作行。
3. 点「换一版 / 改短 / 换平台 / 反馈」：追加消息并生成新卡；旧卡仍保留（append-only，不丢历史）。
4. 点「存进日历」：默认日期为明天、时间 20:00，保存后日历页新增一条 `kind=content`、`source=chat` 的条目，按钮状态变「已排期 ✓」。
5. 点「去发布」：发布中心草稿已填入标题/正文/平台/标签，并出现 toast。
6. 纯文字回复（仅聊天模式）不崩溃，不出现虚假的「已保存到内容库」。
7. 输出产物在 `outputs` 中：点「已保存到内容库 →」跳到对应内容库路径（复用现有 hash 跳转）。
8. 键盘与屏幕阅读器可用；Esc 关闭日期浮层并把焦点还给触发按钮。

---

## 4. 组件与落地顺序（供后续实现参考，当前不改代码）

### 4.1 设计组件清单

| 组件（设计层） | 职责 | 复用/新建 |
|---|---|---|
| `FirstRunFlow` | 驱动 F1→F2→F3→F4→F5 的 stage 与恢复 | 新建（前端组件层） |
| `ReadinessGate`（F2） | 引擎/模型检查与引导 | 复用 `SettingsPanel` 入口，新增精简状态卡 |
| `QuickPersonaCard`（F3） | 3 问轻画像 | 复用 `buildProfile`，保留 `OnboardingWizard` 为“补充更多” |
| `QuickStartWizard`（F4） | 平台 + 主题 + 热点快选 + 发起会话 | 复用 `handleUseTopic` 思路、`fetchTrends(true)` |
| `NewbieChecklist` | 首页任务清单（真实数据打勾、收起/跳过/毕业） | 新建，数据来自现有 `fetchStatus/bootstrap/outputs/schedule/accounts/personas` |
| `DeliverableCard` | 成品卡渲染与动作 | 在 `MessageBubble` 之上封装，复用 `ArtifactGallery`、`extractArtifacts`、`linkifyOutputs`、`createSchedule`、`PublishDraft` |
| `FollowUpPromptBuilder` | 统一生成改写追加文案 | 新建纯函数 |

### 4.2 建议落地顺序

1. **阶段 A（引导最小闭环）**：F1 欢迎 + F2 准备就绪 + F3 三问画像 + F4 向导 + F5 提示条；`easel_first_run_v1` 持久化。
2. **阶段 B（任务清单）**：首页清单 + 真实数据打勾 + 收起/跳过/毕业。
3. **阶段 C（成品卡）**：识别规则 + 折叠预览 + 基础动作（复制/换一版/存日历/去发布/更多）。
4. **阶段 D（打磨）**：改写追加文案、反馈 chip、浮层体验、无障碍与移动端。

### 4.3 待确认事项

- 「3 步图文」的具体内容与截图（F2），需产品/开发确认后用真实步骤写死进帮助弹层。
- 仅聊天模式下清单第 3 步的文案与判定（「完成第一次对话」）。
- 是否需要「示例项目/示例内容」（本期不纳入，避免引入假数据；可在后续单独评估）。
- 文案是否统一使用「Easel」而非「创作台」；术语表中 `技能库` 是否在小白模式显示为「能力」。
