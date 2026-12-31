# Easel 连接指南

工具为空、返回 `401` / `503` / 连接失败时按本文排查。Easel 由 **Easel Engine（Python FastAPI）
+ dsh 插件（dsh-plugin-easel）** 组成：

```
dsh (web/desktop)  ──X-Easel-Token──▶  Easel Engine  http://127.0.0.1:7860  ──▶  平台账号/发布/热点/产物
   └─ dsh-plugin-easel（工具 + 技能 + 审批门禁 + 媒体代理）
```

## 首次配置

1. 启动 Easel Engine（在 Easel 项目根目录）：
   ```bash
   easel web --port 7860
   ```
   （或 `python web/app.py`；端口以实际为准，需与插件配置 `engineUrl` 一致）
2. 生成并写入 agent token（写入 `<Easel 根>/.env` 的 `EASEL_AGENT_TOKEN`）：
   ```bash
   node dsh-plugin/scripts/easel-dsh.mjs install-token
   ```
3. 确认 dsh 已安装插件：`dsh plugin --profile web add <dsh-plugin 路径>`，
   然后重启 dsh 或刷新页面加载插件。
4. 体检：
   ```bash
   node dsh-plugin/scripts/easel-dsh.mjs doctor
   ```
   正常应显示：token 已配置、Engine 可访问（`ok: true`）、技能目录找到 `skills/builtin`（118 个技能）。

## 常见错误

| 现象 | 原因 | 处理 |
|---|---|---|
| 工具返回「token 未配置」 | `EASEL_AGENT_TOKEN` 未设置 | 运行 `easel-dsh.mjs install-token`，或设置环境变量 |
| 401 token 无效 | 插件读到的 token 与 Engine 不一致 | 确认插件 `engineUrl` 指向同一 Engine；重新 `install-token` |
| 503 agent API 未启用 | Engine 侧没有配置 token | 在 Easel 根 `.env` 写入 `EASEL_AGENT_TOKEN=...` 后重试 |
| 连接失败/超时 | Engine 未启动或端口不对 | 启动 `easel web --port 7860`，核对插件 `engineUrl` |
| 看不到 Easel 技能 | `EASEL_ROOT`/`skillsRoot` 指向错误 | 设置 `EASEL_ROOT` 为 Easel 项目根，或插件配置 `skillsRoot` |
| 工具列表为空 | 插件未启用或加载失败 | 看 dsh 插件页/日志里 `[easel]` 前缀日志；检查 `dsh --profile web --dump-config` 是否有 easel 层 |

## 安全边界

- 插件只通过公开 Cordis 服务接入（`ctx.tools`、`ctx.skills`、`ctx.on('tools/pre-execute')`、
  可选 `ctx.webServer`），不修改 dsh 源码/安装目录，可随 dsh 官方版本升级。
- Engine 的 `/api/agent/*` 全部要求 `X-Easel-Token`，未配置 token 时 fail-closed（503）。
- 媒体预览通过 dsh web 的同源代理路径 `/plugins/dsh-plugin-easel/media/<相对 outputs 的路径>`
  （需要已登录 dsh web，会话 Cookie 鉴权）。
