# dsh 插件模式（dsh-plugin-easel）

把 Easel 的内容运营能力（我的频道、内容日历、热点发现、选题库、内容库、账号画像、多平台发布、数据复盘）
以 DeepSeek Harness（dsh）标准 out-of-tree bundle 的方式接入 dsh web / desktop：
**dsh 提供会话、审批、技能、调度与 UI 壳；Easel Engine（现有 FastAPI）继续承担领域执行。**

```
dsh (web/desktop)  ──X-Easel-Token──▶  Easel Engine  127.0.0.1:7860  ──▶  平台账号/发布/热点/产物
   └─ dsh-plugin-easel（45 个工具 + 技能提供方 + 审批门禁 + 媒体代理）
```

## 组成

| 文件 | 说明 |
|---|---|
| `dsh-plugin/package.json` | 标准 npm bundle：`dsh.bundle.patch`（两个 patch 文件）+ `engines.dsh`（`>=0.4.0-rc.1 <0.5.0`） |
| `dsh-plugin/cordis.patch.yml` | 插入 `easel-host` 插件行（配置：`engineUrl` / `easelRoot` / `timeoutMs`） |
| `dsh-plugin/easel.preset.yml` | 声明 `preset-easel`：Easel 人设、`agent-instructions`、技能目录、bash/pwsh/fs/web/schedule/present/compaction/subagent/todo 等工具集 |
| `dsh-plugin/lib/index.js` | 入口：注册全量工具、`tools/pre-execute` 审批门禁、技能提供方、可选媒体代理路由 |
| `dsh-plugin/lib/tools/*.js` | 8 个域的 45 个 raw `ToolDefinition`（channels/discover/planning/publish/library/profile/analytics/ops） |
| `dsh-plugin/skills/easel/` | 入口技能 `SKILL.md` + references（连接指南 / 工具索引 / 五层工作流 / 发布安全） |
| `dsh-plugin/scripts/easel-dsh.mjs` | `install-token` / `status` / `doctor` |
| `easel/agent_api.py` | Engine 侧 `/api/agent/*`（`X-Easel-Token` 鉴权，未配置 token 时 503 fail-closed） |
| `easel/platforms.py` | 10 平台规格单一真源（与 `web/frontend/.../PublishPage.tsx` 常量对齐，有测试守护） |

## 安装与启用

```bash
# 1) 启动 Easel Engine（默认 7860）
easel web --port 7860

# 2) 生成 agent token（写入 Easel 根目录 .env 的 EASEL_AGENT_TOKEN）
node dsh-plugin/scripts/easel-dsh.mjs install-token

# 3) 安装插件到 dsh 的 web profile（在仓库根目录执行，参数用相对路径或已发布包名）
dsh plugin --profile web add ./dsh-plugin

# 4) 体检
node dsh-plugin/scripts/easel-dsh.mjs doctor
```

装好后刷新 dsh web：会话里出现 Easel 工具与入口技能 `easel`；新建会话时 preset 可选「Easel 内容运营」。
工具注册在宿主全局层，因此标准/聊天 preset、IM bot 会话、`dsh-schedule` 投递的会话也可以直接使用。

### 配置项（`easel-host` 行）

| 字段 | 默认 | 说明 |
|---|---|---|
| `engineUrl` | `http://127.0.0.1:7860` | Easel Engine 地址 |
| `easelRoot` | `EASEL_ROOT` 或当前目录 | Easel 项目根（技能目录默认 `<easelRoot>/skills/builtin`） |
| `skillsRoot` | 空 | 显式指定技能目录 |
| `timeoutMs` | `30000` | 请求超时（毫秒） |
| `token` | 空 | 直接填写 agent token；默认读 `EASEL_AGENT_TOKEN` 或 `<easelRoot>/.env` |

## 工具面（45 个）

- **系统**：`easel_status`、`easel_connection_help`、`env_status`、`env_install`*、`env_job_status`
- **我的频道**：`list_channel_platforms`、`get_channel_platform`、`list_channels`、`account_whoami`、
  `account_login_start`、`account_login_status`、`account_login_sms`、`account_save_credentials`*、`account_logout`*
- **发现**：`list_trends`、`list_trend_sources`、`create_trend_source`*、`update_trend_source`*、`delete_trend_source`*
- **选题与日历**：`list_ideas`、`create_idea`、`update_idea`、`delete_idea`*、`list_schedule`、
  `create_schedule_item`、`update_schedule_item`、`delete_schedule_item`*、`schedule_context`
- **发布**：`get_publishing_policy`、`publish_prepare`、`publish_submit`*、`publish_status`、
  `publish_submit_sms`*、`export_manual_publish`
- **内容库**：`list_outputs`、`read_output`、`delete_output`*
- **画像**：`list_personas`、`get_persona`、`save_persona_file`、`delete_persona`*、`build_profile`、`profile_build_status`
- **复盘**：`analytics_platforms`、`fetch_analytics`

`*` 表示在 `tools/pre-execute` 返回 `{ kind: 'ask' }`，进入 dsh 原生审批 UI（用户拒绝则不执行）。

## 升级兼容策略（跟着 dsh 官方升级）

1. **零 fork / 零源码修改**：out-of-tree npm bundle，通过 `dsh plugin --profile <p> add <pkg>` 安装/更新。
2. **零 dsh 运行时 import**：插件只 import Node 内置模块与自身文件；只依赖公开 Cordis 服务
   `ctx.tools.register` / `ctx.skills.registerProvider` / `ctx.on('tools/pre-execute')` /
   可选 `ctx.get('webServer')?.register` / `ctx.logger` / `ctx.effect`。
   `@deepseek-ai/schemastery` 仅用于可选 Config schema，解析失败自动降级为 YAML 配置。
3. **版本约束**：`engines.dsh` 声明兼容范围；升级 dsh 后先跑插件单测与临时 `DSH_HOME` 冒烟
   （`--dump-config` 应出现 `dsh-plugin-easel` 层与 `preset-easel`；`--dump-config-schema` 应导入插件、
   `easel-host` 状态为 `schema`），再调整范围。
   注：`--dump-config-schema` 在含内置 preset 的 web profile 上本身会因既有诊断以非零退出
   （无插件的原始 web profile 同样如此），以 Easel 条目是否被收集为准。
4. **特性探测**：可选服务缺失（无 `webServer` / 无 `skills`）时跳过对应模块并记录 `[easel]` 日志，不阻塞启动。

## Engine 侧 Agent API

`/api/agent/*` 全部要求请求头 `X-Easel-Token` 与 `EASEL_AGENT_TOKEN`（进程环境或项目 `.env`）一致：

- 未配置 token → `503`（fail-closed）
- 缺失 / 错误 → `401`
- 路由复用 `web.app` 既有处理函数与存储（`easel/agent_api.py`），不重写业务逻辑；
  既有前端 108 个 `/api/*` 路由不受影响。

主要端点：`/status`、`/platforms`、`/channels`、`/trends`、`/trends/sources`、`/ideas`、`/schedule`、
`/publishing-policy`、`/publish/prepare`、`/publish/{platform}`、`/publish/{platform}/status`、
`/publish/{platform}/sms`、`/manual-publish/{platform}/export`、`/outputs`、`/output`、`/personas`、
`/personas/{name}/file`、`/profile/build`、`/analytics/*`、`/env/*`。

媒体预览：插件在 dsh web 上注册同源代理前缀 `/plugins/dsh-plugin-easel/media/<相对 outputs 路径>`
（`auth: required`，复用 dsh 浏览器会话认证）；`read_output` 对二进制文件返回 `previewPath`。

## 测试

```bash
# 引擎侧
python -m pytest tests/test_agent_api.py -q

# 插件
cd dsh-plugin && node --test tests/*.test.mjs   # 使用 dsh 前端同版本 Node（v24.23.0）
```

## 后续（M2+）

- 客户端面板（待 dsh 公开 client 插件构建工具）；dshmarket 上架；`dsh-schedule` 自动化模板与
  `dsh-im-bundle` 多 bot dispatch 模板；画像/工作区上下文注入（`easel-context`）；
  `engines.dsh` 双轨 CI（锁定版 + npm 最新 rc）。
