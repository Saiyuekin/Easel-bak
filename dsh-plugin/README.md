# dsh-plugin-easel

Easel 内容运营工作台的 DeepSeek Harness（dsh）插件：把「我的频道」、内容日历、热点发现、
选题库、内容库、账号画像、多平台发布与数据复盘，以原生工具 + 技能 + 审批门禁的方式接入
dsh web / desktop。

## 组成

```
dsh-plugin-easel/
├─ package.json             # dsh.bundle.patch: [cordis.patch.yml, easel.preset.yml]
├─ cordis.patch.yml         # 插入 easel-host 插件行（Config: engineUrl / easelRoot / timeoutMs）
├─ easel.preset.yml         # 声明 easel preset（人设 + 原生指令 + 技能目录 + 基础工具）
├─ lib/
│  ├─ index.js              # 入口：注册全量工具、审批门禁、技能提供方、媒体代理路由
│  ├─ config.js             # 配置规范化 + .env token 解析
│  ├─ engine.js             # Engine API 客户端（X-Easel-Token）
│  ├─ approval.js           # RISK_ASK 工具 → tools/pre-execute 返回 ask
│  ├─ skill-provider.js     # 扫描 Easel skills/builtin + 内置入口技能 easel
│  ├─ media.js              # 可选：dsh web 同源媒体/产物代理路由
│  └─ tools/                # channels / discover / planning / publish / library / profile / analytics / ops
├─ skills/easel/            # 入口技能 SKILL.md 与 references（connection/tools/workflows/publishing）
├─ scripts/easel-dsh.mjs    # install-token / status / doctor
├─ locale/                  # 插件页元数据（zh / en）
└─ tests/                   # node:test 单测（tools/engine/approval/skill-provider/media/cli）
```

## 安装

前置：本机已安装 `@deepseek-ai/dsh`（>= 0.4.0-rc.1 < 0.5.0）与 Easel（Engine）。

```bash
# 1) 在 Easel 根目录启动 Engine（默认 7860）
easel web --port 7860

# 2) 生成 agent token（写入 Easel 根目录 .env 的 EASEL_AGENT_TOKEN）
node dsh-plugin/scripts/easel-dsh.mjs install-token

# 3) 把插件装进 dsh 的 web profile（本地目录用 file: 前缀）
dsh plugin --profile web add file:<绝对路径>/dsh-plugin

# 4) 体检：token / Engine / 技能目录
node dsh-plugin/scripts/easel-dsh.mjs doctor
```

装好后重启 dsh 或刷新 dsh web，会话里即可看到 Easel 工具（`easel_status`、`list_channel_platforms`、
`publish_prepare` 等）与入口技能 `easel`；自动化、IM bot 等其它会话同样可用（工具注册在全局层）。

### 配置

`cordis.patch.yml` 里的默认配置（也可在 profile 的 `cordis.patch.yml` 或插件配置里覆盖）：

| 字段 | 默认 | 说明 |
|---|---|---|
| `engineUrl` | `http://127.0.0.1:7860` | Easel Engine 地址 |
| `easelRoot` | 环境变量 `EASEL_ROOT` 或当前目录 | Easel 项目根目录（技能目录 = `<easelRoot>/skills/builtin`） |
| `skillsRoot` | 空 | 显式指定技能目录（覆盖默认推导） |
| `timeoutMs` | `30000` | 请求超时（毫秒） |
| `token` | 空 | 直接填写 agent token（默认读 `EASEL_AGENT_TOKEN` 或 `<easelRoot>/.env`） |

## 工具（45 个）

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

带 `*` 的工具在 `tools/pre-execute` 阶段返回 `{ kind: 'ask' }`，进入 dsh 原生审批 UI；
被拒绝时不会执行。其余工具直接执行。

## 升级兼容策略

1. **不 fork dsh**：out-of-tree npm bundle，通过 `dsh plugin --profile <p> add <pkg>` 安装/更新；
   不修改 dsh 源码或安装目录。
2. **零 dsh 运行时 import**：插件只 import Node 内置模块与自身文件；对 dsh 只依赖公开服务
   `ctx.tools.register` / `ctx.skills.registerProvider` / `ctx.on('tools/pre-execute')` /
   可选 `ctx.get('webServer')?.register` / `ctx.logger` / `ctx.effect`。`@deepseek-ai/schemastery`
   仅用于可选 Config schema，缺失时自动降级为 YAML 配置。
3. **版本约束**：`engines.dsh` 声明兼容范围（`>=0.4.0-rc.1 <0.5.0`）；升级 dsh 后先跑
   `node --test tests/*.test.mjs` 与临时 `DSH_HOME` 的 `--dump-config` / `--dump-config-schema`
   冒烟，再放宽/收紧范围。
4. **特性探测**：可选服务缺失（无 `webServer`/无 `skills`）时跳过对应模块并记录日志，不阻塞启动。

## 开发与测试

```bash
# 使用与 dsh 前端同版本的 Node（>= 22；本机为 nvm v24.23.0）
node --test tests/*.test.mjs
```

Engine 侧对应接口在 `easel/agent_api.py`（`/api/agent/*`，`X-Easel-Token` 鉴权，未配置 token
时 503 fail-closed），并有 `tests/test_agent_api.py` 覆盖。

## 已知限制（M2+）

- 未提供 dsh web 的自定义客户端面板（dsh 尚未公开 client 插件构建工具）；Easel 控制台为独立 Web。
- 画像/工作区上下文注入（`easel-context`）与 `dsh-schedule` 模板、多 bot dispatch 模板见 M2/M3。
- 媒体代理路由提供同源预览链接，工具输出中的 `previewPath` 以 `/plugins/dsh-plugin-easel/media/...` 形式返回。
