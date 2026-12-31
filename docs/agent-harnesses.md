# Agent 底座接入与本地测试

Easel 将执行底座与模型供应商分开。Web **设置 → 模型配置 → 对话与脚本** 统一选择执行引擎
（仅聊天模式、DeepSeek Harness、OpenCode、Codex、Hermes 或通用 ACP）并配置统一模型；
仅聊天模式与 DeepSeek Harness 共用同一份 `.env` 模型配置（自动同步到 dsh）。
标准安装默认安装并使用 DeepSeek Harness（dsh）；`bash setup.sh --api` / `.\setup.ps1 -SkipOpenClaw`
选择仅聊天模式；设置中可切换到已安装的其它底座，不自动安装 Codex / OpenCode / Hermes。
没有 Agent 配置的环境回退到仅聊天模式。已保存的底座选择继续生效，不自动切换。
**OpenClaw 底座已移除**：存量 `runtime: openclaw` 配置会在读取时报
「OpenClaw 底座已移除，请重新选择执行引擎」，原 OpenClaw 会话历史保留在
`~/.openclaw-easel` 不迁移；请新建对话并选择 DeepSeek Harness。

## Codex 完整使用流程

1. 在设置中选择 Codex，点击「登录 Codex」，在自动打开的官方页面完成 ChatGPT
   授权。Easel 会自动更新登录状态；已经登录的用户无需重复登录。
   也可在启动 Easel 的同一账户下运行 `codex login`。
2. 点击「拉取模型」，选择模型。「推理强度」选项来自该模型的原生列表；留空沿用
   Codex 配置，更换模型时回到默认。Easel 不修改原生配置文件。
3. 「Codex 连接」读取登录类型和可用的额度窗口；登录状态、模型目录和推理可用性
   是三个不同的检查。自定义供应商可以不需要 OpenAI 登录；未提供额度窗口不表示额度为零。
4. 点击「测试连接」，用当前预览模型及强度发起一次简短推理。测试使用独立临时会话、
   只读权限、不接受额外授权，不修改 Easel 设置或聊天历史，会消耗少量模型用量。
5. 点击「保存底座」再新建对话。上传 PNG / JPEG / WebP / GIF 时，经过会话归属及
   路径校验的附件以 Codex 原生 `localImage` 传入。其它附件保留文件清单，由工具或技能处理。

执行过程显示命令开始与结束、退出码、修改文件、计划进度，以及原生报告的会话累计
token 用量（输入、输出、缓存输入）。这个统计不是费用估算，也不能把原生 `last`
模型请求的用量误当作整个工具执行轮的用量。原生 CLI 没有报告时不编造数字。
登录过期、额度耗尽、限流、模型/强度不支持、网络错误和超时分别给出处理建议；
原生 stderr 只做有界分类，不回显原文。状态接口不返回邮箱、令牌或余额详情。

登录授权由 Codex 原生接口管理，凭证由其自身保存，Easel 不接收账号密码或迁移认证。已有的逐次授权、
显式停止、流式断线重连和原生会话续接机制继续生效；网页断线不会取消后台任务。
停止或服务关闭后不会自动重发提示词，避免重复执行有副作用的操作。

相关设置为 `outputs/_harness/config.json` 中的 `models.codex`、`codex_effort`、
`sandbox` 和 `codex_auto_approve`。设置页的「刷新状态」与「测试连接」也可分别通过
`GET /api/settings/harness/codex/status`、`POST /api/settings/harness/codex/probe`
调用；后者接受 `model` 和 `effort`，同时只允许一个连接测试。

协议字段可用当前 Codex CLI 的 `codex app-server generate-json-schema --experimental --out <临时目录>`
核对；该命令仅生成 schema，不登录或调用模型。不同 CLI 版本的可用功能可能不同。

### 网页登录

「登录 Codex」使用原生 `account/login/start` 的浏览器流程，等待匹配该次请求的
`account/login/completed` 后刷新状态。浏览器拦截新窗口时，可以点击「打开官方登录页」。
远程部署或本地回跳不通时，可取消当前尝试，再使用「验证码登录」：在官方页面输入
设置页展示的验证码。账号可能需要先在 ChatGPT 安全设置中启用设备代码登录。

同一 Easel 服务同时只保留一次登录尝试。关闭设置或刷新网页后，可以继续查看该次
登录进度；等待超过 10 分钟、主动取消或服务退出时会清理登录进程。取消操作不调用
退出账号接口。登录期间暂停新的 Codex 对话和连接测试，完成后刷新原生连接。
失败提示不回显原始 OAuth 错误，官方登录链接和验证码不写入项目文件或日志。

登录成功后同一处会显示「退出登录」。确认后 Easel 调用 Codex 原生
`account/logout`，退出当前操作系统账户保存的 Codex 账号；它不会删除 Easel 对话、
内容项目、模型选择或附件。退出期间不会自动注销 B 站等平台账号；再次点击「登录
Codex」即可重新授权。正在执行对话、连接测试或登录时，退出请求会被拒绝，避免
中途撤销凭证导致本轮状态不一致。退出操作结束前禁止新的 Codex 对话、账号操作、
连接测试及底座设置变更；其它窗口可以查看退出进度，完成后刷新账号状态。
退出请求失败或中断时显示结果待确认，请刷新原生账号状态，不假定凭证仍有效。

此入口面向本机运行的 Easel；登录绑定运行服务的操作系统账户，不能用来隔离多人
共用服务器时各自的账号。它也不代替 Codex 的安装。API 为
`GET/POST /api/settings/harness/codex/login` 和
`POST /api/settings/harness/codex/login/cancel`，后者必须携带当前尝试的 `id`。

底座决定谁负责执行对话和工具，连接由适配器自动管理。所有执行引擎的模型供应商与认证
沿用各自原生 CLI 配置。
原有 API 直连整合为执行引擎列表中的 **仅聊天模式**，不再单独展示连接方式。
选择框右侧的说明图标支持悬停和键盘聚焦，说明它直接调用模型 API、不启动 Agent，
适合问答、写作和内容分析，但不能运行本机工具或技能。API 地址、模型与 Key 在下方配置。
媒体通道配置独立，不随对话底座迁移。这里保留原有配置键和会话历史，避免删入口造成回归。

## 原生客户端交互并发上限

## 原生客户端交互并发上限

Easel 默认不增加工具调用次数或任务总运行时间预算，也不改变底座既有超时、
权限或以下协议资源保护。

Codex / ACP 的每条原生连接最多保留 64 个尚未完成的客户端请求（例如权限确认）。
收到超限请求时，本轮以明确错误结束并关闭连接，清理待处理交互；会话池不会复用此连接。
完成的请求会释放名额，不累计计入后续批次。此限制不自动重试或重新发送原始提示词。
它是协议资源保护，不是工具调用预算，也不证明外部工具副作用已经撤销。

私有 stdio JSON-RPC 单行消息上限为 64 MiB（UTF-8 字节，不含换行），允许 ACP
`session/load` 回放超过旧 4 MiB 上限的合法历史。超过上限时明确报告消息过大并关闭
连接，不自动截断、重发提示词或改建新会话；更大的历史应由 Agent 分块发送。
其它读取异常只显示异常类型，不附原始消息、异常正文或子进程 stderr，避免泄露
对话和凭证。无效 JSON / UTF-8 仍按协议错误终止；客户端请求的 64 并发保护不变。
原生请求解析、格式或参数错误（含 `INVALID_REQUEST`）使用固定提示，不回显原生
错误正文或 `data`；其它原生错误仍沿用限长与环境凭证脱敏。

## 设计与 PR #40

PR #40 的运行时适配层思路值得保留，但其基于较早的主分支，直接覆盖会丢失后续的
Windows 启动、API 直连、会话锁和登录修复。这次不整块合并旧文件。内部
`Adapter.run` 契约统一事件、问答、取消和原生会话 ID：

| 底座 | 接入方式 | 认证 | 权限 |
| --- | --- | --- | --- |
| 仅聊天模式 | 模型 API 直连，无需 CLI | 独立 `EASEL_DIRECT_API_*` 配置 | 无本机工具 |
| OpenCode | `opencode acp`，私有 stdio ACP v1 | `opencode auth login` | OpenCode 原生策略，ACP 权限请求交由 Web 确认 |
| Codex | `codex app-server`，私有 stdio 原生 RPC | `codex login` 或原生配置 | 默认 workspace-write，网络受限；额外授权需逐次确认 |
| Hermes Agent | `hermes --profile easel acp`，私有 stdio ACP v1 | 由 Hermes 的独立 `easel` profile 管理 | Hermes 原生策略；Easel 权限确认只提供允许本次 / 拒绝 |
| DeepSeek Harness | `dsh --profile acp`，标准 ACP stdio | 统一模型配置（`EASEL_DIRECT_API_*`，自动生成 dsh `--patch`）或 dsh 原生设置 | dsh 原生策略；ACP 权限请求交由 Web 确认 |
| 通用 ACP | 本机管理员配置的 argv | 对应 Agent 原生登录 | 对应 Agent 原生策略，不声称提供操作系统沙箱 |

## DeepSeek Harness（dsh）

[DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness)（`dsh`，npm 包
`@deepseek-ai/dsh`）是 DeepSeek 官方开源的 agent harness，自带文件、命令、浏览器与技能
工具体系。Easel 通过它的标准 ACP 服务（`dsh --profile acp`，stdio JSON-RPC）接入，
复用与 OpenCode / Hermes 相同的 ACP 适配层：会话进程池、权限确认桥、停止/超时回收与
引擎无关的技能注入（`harness_instructions`，无需 workspace 同步）。

安装（需 Node 24.22.3+ 或 26.13.1+）：

```bash
npm install -g @deepseek-ai/dsh@latest --registry=https://registry.npmjs.org
dsh --version
```

安装器模式：`bash setup.sh --dsh`（Linux / macOS）或 `.\setup.ps1 -Dsh`（Windows），
默认安装 npm 最新版本的 dsh 并把新装环境的执行引擎初始化为 `deepseek`；已有保存的底座不受影响。
国内镜像 `npmmirror` 尚未收录 `@deepseek-ai/dsh`，安装器会先探测所选 registry，
查不到该版本时显式改用 `registry.npmjs.org`，不会把「包不存在」当作网络故障。
版本可用 `EASEL_DSH_VERSION` 显式固定；dsh 处于 developer preview，升级前请回归验证。

Web 启动自动补装：`easel web`（含直接启动 `web/app.py`）会在后台探测一次 dsh；若未安装且本机
Node/npm 满足要求（Node ^24.22.3 或 >=26.13.1），自动执行 `npm install -g @deepseek-ai/dsh@latest`
（优先当前 npm 全局 prefix，不可写时落到 `~/.npm-global`，固定走 registry.npmjs.org），成功后将
bin 目录加入当前进程 PATH，并在尚未保存底座选择时把执行引擎初始化为 `deepseek`（已有选择不变）。
自动安装不阻塞 Web 启动，失败只写日志并在 1 小时内不重试；设 `EASEL_AUTO_INSTALL_DSH=0` 可关闭，
`EASEL_DSH_VERSION` / `EASEL_DSH_REGISTRY` 可覆盖版本与源。安装完成后在设置页点「重新读取」即可
选择 DeepSeek Harness。

设置页安装/更新/卸载：在「设置 → Agent 底座」选中 DeepSeek Harness、OpenCode 或 Codex 时，可点击
「安装」（默认 npm 最新版：`@deepseek-ai/dsh@latest` 固定走 `registry.npmjs.org`、`@opencode/cli@latest`、
`@openai/codex@latest`）、「更新到 x.y.z」或「卸载」。版本区通过 `GET /api/settings/harness/versions`
比较已安装版本与 npm `latest`（注册表结果缓存 10 分钟、失败缓存 60 秒），有更新时显示「发现新版本」；
操作在后台线程执行并通过 `/api/env/job/{jobId}` 查询进度，完成后自动刷新。正在作为当前底座使用的
引擎不允许卸载（需先切换到其它引擎或仅聊天模式）；Hermes 与通用 ACP 仍按各自的安装提示手动配置。
dsh 版本仍可用 `EASEL_DSH_VERSION` 显式固定。

### 统一模型配置（Easel 与 dsh 共用一份）

在 Web「设置 → 模型配置 → 对话与脚本」填写一次模型配置（写入项目 `.env` 的
`EASEL_DIRECT_API_BASE_URL` / `EASEL_DIRECT_API_MODEL` / `EASEL_DIRECT_API_KEY`，支持任意
OpenAI 兼容网关，无需鉴权的本地网关可留空 Key），仅聊天模式与 DeepSeek Harness 会同时生效：

- 支持配置多个 LLM：点击「+ 添加 LLM」新增配置，点击行尾「主/备」选择主配置；配置列表保存在
  `outputs/_harness/llm.json`（Key 仅服务端保存，接口只返回脱敏值），主配置自动同步到 `.env`
  的 `EASEL_DIRECT_API_*`。切换主配置后下一轮对话/dsh 立即使用新配置，无需重启 Easel 或 dsh。

- 保存时 Easel 在 `outputs/_harness/dsh-model.patch.yml` 生成 dsh 配置覆盖层（位于
  `EASEL_OUTPUTS_DIR` 配置的目录下），每次 `DeepSeekAdapter.run` 启动 dsh 前也会按当前配置
  重新校验/生成；dsh 以 `dsh --profile acp --patch <该文件>` 启动。
- 覆盖层用 `- insert:` 添加独立路由 `easel-gateway`（插件
  `@deepseek-ai/dsh-llm-pi-ai/provider`，`api: openai-completions`，`baseURL` 即统一配置的
  根地址），并覆盖 `acp` 的 `provider` / `model` 选择。你原有的 dsh 原生 provider 与 profile
  配置保留不动；Easel 不修改 `~/.dsh` 下任何文件。
- **密钥不落盘到覆盖层/配置文件**：provider 只声明 `apiKeyEnv: EASEL_DSH_MODEL_API_KEY`，
  Easel 把 `EASEL_DIRECT_API_KEY` 的值通过 dsh 子进程环境传入（dsh 凭据解析按需读取启动环境）。
  如果统一配置未填 Key，则覆盖层省略 `apiKeyEnv`，走 keyless 路由。
- 清空统一模型配置后，过期覆盖层会被删除，dsh 回到自身原生设置（`~/.dsh/.credentials.yaml`
  与 `profiles/<profile>/cordis.patch.yml`）；仍可直接运行 `dsh web` → 设置 → 模型 用原生方式配置。
- Agent 底座设置中的「模型覆盖」在 DeepSeek Harness 下也会并入覆盖层的 `acp.model` 与
  `models` 列表，而不是发起 `session/set_config_option`。
- 模型/根地址/Key 保存后在下一轮对话生效，无需重启 Easel；保存时会清掉 systemd
  `EnvironmentFile` 启动时注入的旧 `.env` 副本，调度器/自动化 runner 也以 `.env` 中的
  模型配置为准，因此 Ubuntu 的 `deploy.sh` systemd 部署同样立即生效。

协议差异说明：dsh 实现标准 ACP 的 `session/resume`（能力声明
`sessionCapabilities.resume`），而不是 OpenCode / Hermes 走的旧路径 `session/load`
（能力声明 `loadSession`）。Easel 的 `DeepSeekAdapter` 相应覆写续接方法；
`session/resume` 响应只含 `configOptions`，未启用统一模型覆盖时的模型切换仍通过
`session/set_config_option` 生效（dsh 无 `session/set_model`）；启用统一模型覆盖时模型由
`--patch` 覆盖层的 `acp.config.model` 决定。停止原因、流式事件、权限应答
（`allow_once` / `reject_once`）与其它 ACP 底座一致。

会话记忆语义（dsh 0.4.0-rc.1 实测）：同一 Easel 进程内，会话按 rpc 进程池复用
（空闲 5 分钟回收），续轮完整保留模型上下文，实测续轮仅约 0.7s（含网络往返）；
Web 重启或进程回收后的 `session/resume` 恢复会话身份与持久化记录，但 dsh 当前
版本不支持 transcript 回放（上游 README 明确标注 unsupported），模型上下文不自动
恢复。需要跨重启记忆的部署请保持 dsh 会话进程活跃，或等待上游支持回放。

会话续接能力以 ACP 能力字段存在为准：dsh 的 `sessionCapabilities.resume` 是空对象 `{}`
（存在即支持），Easel 不会把它误判为不支持；首轮因上游模型错误失败后仍保留会话绑定，
重试或下一轮会通过 `session/resume` 继续同一原生会话。dsh 透传的上游模型 HTTP 错误
（如额度不足、限流、认证失败、模型不可用）会被转换为可读提示（状态码 + 上游摘要 +
处理建议），不再显示原始嵌套 JSON，也不会在提示中回显 API Key。

验收要点（在 `docs/agent-harnesses.md` 既有验收清单之外）：

- 切换 DeepSeek Harness 后新建对话，验证文字回复与流式输出；
- 同一对话续接：dsh 的持久化 session（跨进程重启）应通过 `session/resume` 恢复并
  正确回忆上文；刷新 Web / 重启服务后同样续接，不新建历史；
- 在 Web「设置 → 模型配置 → 对话与脚本」保存统一模型/Key 后，仅聊天模式与 DeepSeek Harness
  都不重启、下一轮对话直接生效；清空统一配置后回到 `dsh web` → 设置 → 模型 的原生配置；
- 工具执行：让它在 `outputs/` 生成小文件，确认 ACP 权限请求经 Web 确认
  （允许一次 / 拒绝各一次）；
- 首轮进程 spawn 的首 token 延迟与后续轮次（进程池复用）延迟实测记录，
  与常驻网关模式对比。

Codex 不必通过第三方 ACP 桥接，以免丢失原生流式事件和权限控制。ACP 作为可复用适配器，
供 OpenCode 与后续实现 ACP 的 harness 接入；非 ACP 底座可在 registry 中注册独立 Adapter。
不公开服务端口，不开启 `danger-full-access`，不自动批准工具权限。

## 安装与配置

安装向导默认安装或复用 DeepSeek Harness（dsh，npm 最新版本，`EASEL_DSH_VERSION` 可固定版本），
也可以在「是否安装或复用 DeepSeek Harness？」处输入 `n` 跳过，仅安装 Easel 与 Web
（仅聊天模式）。无人值守安装可以显式选择：

```bash
bash setup.sh            # 默认安装 DeepSeek Harness
bash setup.sh --dsh      # 同上，跳过选择提示
bash setup.sh --api      # 仅聊天模式，不安装 Agent CLI
```

Windows PowerShell：

```powershell
.\setup.ps1 -Dsh -NonInteractive
.\setup.ps1 -SkipOpenClaw -NonInteractive   # 仅 Web（仅聊天模式）
```

安装后运行 `easel web`，在「设置 → 模型配置 → 对话与脚本」填写统一模型配置（自动同步到 dsh），
或运行 `dsh web` 在「设置 → 模型」保存 DeepSeek API Key；随后新建对话即可使用。
尚未配置 Key 时也可以进入 Web、管理配置与账号，但对话需要 Key 或切换到已认证的其它引擎。
重跑安装不会覆盖已保存的底座、模型、沙箱或凭证，不用 `EASEL_AGENT_RUNTIME` 锁住页面选择。

在运行 Web 的同一服务器账户下安装所需 CLI，并完成原生认证：

```bash
npm install -g @opencode/cli
opencode auth login
npm install -g @openai/codex
codex login
npm install -g @deepseek-ai/dsh@latest
dash web   # 在「设置 → 模型」保存 DeepSeek API Key
# Linux / macOS: official Hermes installer; Windows: use the official PowerShell installer
curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash
# Windows: https://hermes-agent.nousresearch.com/docs/getting-started/installation
hermes pm install --extra acp
hermes profile list
```

若列表中没有 `easel`，再运行：

```bash
hermes profile create easel --no-skills
```

已有同名 profile 时先确认其用途和状态，不要覆盖或删除。确认该 profile 可用后，在其中完成模型供应商登录：

```bash
hermes --profile easel setup
```

Easel 只以 Hermes CLI 的 `--profile easel` 启动 `acp` 和 `acp --check`，不会读取、复制或改写默认 Hermes profile 的配置与凭证；Easel 也不会把自身 `.env` 中的模型/API 凭证传给 Hermes。Hermes profile 隔离的是 Hermes 自己的配置、会话、记忆和技能，不是操作系统沙箱；工具仍以运行 Easel 的账户权限访问该账户可读写的文件，权限策略仍由 Hermes 管理。安装向导 `setup.sh` / `setup.ps1` 不负责安装 Hermes。

将内置技能安全地复制到该 profile 的 Hermes home：

```bash
python -m easel.commands.hermes_skills
```

脚本通过 `hermes --profile easel config path` 确认 profile 目录，并校验它属于所选的 Hermes 根目录。支持显式 `HERMES_HOME`、Linux/macOS 的 `~/.hermes`，以及 Windows 的 `%LOCALAPPDATA%/hermes` 与传统 `~/.hermes` 布局；已有 `HERMES_HOME` 指向另一 profile 时，仍在同一根目录选择 `easel`。只有在 `easel` profile 已存在时才复制缺失技能；复制先完成到临时目录，中途失败不留下半截技能，不复制运行时 `.env`、Cookie 或公众号凭据文件，也不会创建不完整 profile。遇到同名技能目录会保留原文件并跳过，不删除额外技能。如需更新某个 Easel 副本，先自行备份并移走那个目录，再运行同步命令。

CLI 需要在 Web 的 PATH 中。`easel web` 在非交互启动遗漏 PATH 时，会补充当前服务器账户下
常见的 npm、nvm、fnm、Volta、用户本地与 OpenCode 安装目录，包括自定义 npm 前缀、
用户 `.npmrc` 和 Windows 的 `%APPDATA%\npm`。macOS 会兼顾 Homebrew 安装路径。
只补充 Web 子进程缺失的 PATH，不覆盖已有 CLI 的优先级，不修改系统环境或任何 Agent 配置。
各 npm 入口（dsh / OpenCode / Codex）优先使用同目录的 Node，避免系统旧 Node
影响恢复的安装；Windows 的 npm shim 使用 Node 或原生程序调用，不通过 shell 拼接命令。
OpenCode Windows npm 入口兼容 V2 `@opencode/cli` 和 V1 `opencode-ai`，按照 PATH
命中的 `.cmd` / `.bat` 实际引用的包和入口启动，不在两个包之间盲目回退。缺失或
无法识别的入口需重新安装并检查 PATH；若 V1/V2 共存且出现原生数据库版本错误，
先核对当前命中的 CLI 版本，不删除或自动迁移用户的数据库。
安装后必要时重启 Web。执行引擎列表不会隐藏未检测到的底座，仍可选择查看配置及安装提示，
但未安装的底座不能保存为当前引擎。配置读取失败时可以点击「重新读取」，无需先切换底座。
自动查找限于运行 Web 的账户及已指定的安装路径，不读取其它用户的登录配置；
自定义服务账户、容器或其它目录安装仍需设置该进程的 PATH 并重启 Web。
所有引擎的认证均由其原生 CLI 管理，Easel 不复制任何 API Key。设置保存到
`outputs/_harness/config.json`，不修改 README、项目 `.env` 中的供应商凭证、
`opencode.json` 或 Codex 配置。模型覆盖留空时沿用 CLI 原生默认；OpenCode 模型通常是
`provider/model`。环境变量 `EASEL_AGENT_RUNTIME` 可固定底座，此时 Web 禁止覆盖。

通用 ACP 的启动参数只能通过服务器上的 `outputs/_harness/acp.json` 配置，
Web 不提供任意命令输入。内容是 JSON argv 数组，不走 shell。例如：

```json
{"command": ["opencode", "acp"]}
```

只对可信管理员提供这个配置入口。Windows 使用可执行程序，npm 工具推荐
`node` 加原生脚本路径，而不是 `.cmd` 或 `.bat`。

## 会话与兼容性

- 切换前必须结束或停止所有运行中任务；切换后新建对话，不在已有会话中悄悄换边。
- 原生会话 ID 与底座持久化绑定，服务重启后续接同一原生会话。
- 已移除的 OpenClaw 会话在读取绑定时明确报错，不迁移原生历史；API 直连会话通过历史文件识别。
- 浏览器 SSE 断开不取消后台 Agent；可用现有 job 回放和 last 接口取回结果。
- Web 的 Codex / OpenCode / ACP 按对话复用私有 stdio 进程，连续追问不重复握手或加载历史。
  空闲 5 分钟自动回收，最多保留 8 个空闲进程；下一轮按原生 ID 续接，而非新建历史。
  显式停止、超时、协议错误、配置变更、删除对话和服务关闭回收相应进程。
  CLI 单次执行仍在结束后回收进程；不自动重试失败的原生会话为新会话。
- 删除 Easel 的对话绑定不会删除 Codex / ACP 的原生历史。
- Easel 提供统一技能目录、Python 环境与输出目录提示，不把任何引擎的私有命令当成其他 CLI 的原生命令。
- 内置技能统一存于 `skills/builtin/`，跨技能共享层仍为 `skills/shared/`。
  Windows 安装与脚本示例使用相同路径。
  Web 启动 Agent 的 cwd 固定为实际安装的 Easel 根目录，不接受用户传入工作目录。
  共享身份、业务规则和人格说明位于 `agents/workspace/`，不绑定某个引擎。
  所有引擎通过消息前缀加载全部工作区 Markdown，再追加当前引擎与运行时路径。
  仅聊天模式没有文件执行能力，不能声明已经加载或执行本地技能。
- Web 展示的聊天记录保存在当前浏览器本地，原生上下文按服务器持久化的会话 ID 续接；
  刷新或 Web 重启不会新建原生会话，但清空浏览器数据或换浏览器不等同于迁移聊天记录。
- ACP 不声明客户端文件 / terminal 能力，因此依赖客户端代执行这些工具的 Agent 暂不支持；
  需要 Agent 自带工具。协议版本必须是 ACP v1；历史续接要求 `loadSession`。
- “CLI 已安装”不是认证成功或模型在线的证明；用实际消息或 `easel ping` 验证。
- `easel chat`、`easel skill`、`easel ping` 使用所选底座。

## 验收建议

### API 配置与模型选择

- 执行引擎选择仅聊天模式后，会立即显示该引擎自己的 API 配置，
  不需要先切换正在使用的底座。修改 API 前先点击“保存底座”，再保存下方配置；
  仅预览不会更改当前引擎、密钥或模型。
- Codex、OpenCode 和 Hermes 的“模型覆盖”提供下拉框，点击“拉取模型”才启动原生 CLI
  读取列表，不在打开设置时自动读取。Codex 使用 `model/list`，OpenCode 使用 `opencode models`，
  Hermes 从 ACP `session/new.models.availableModels` 读取；Hermes 查询使用独立的短暂 ACP 进程和会话，不发送提示词或复用聊天进程。
  列表由原生配置提供，不代表每个模型都已授权可用。
- 可选择其它 GPT 模型或 OpenCode 供应商模型，也可手动填写模型 ID；
  留空沿用原生 CLI 默认模型。保存后请新建对话，原有历史仍绑定原底座与会话。
  读取列表失败时保留原有模型设置；原生认证仍由对应 CLI 管理。

1. 先用 DeepSeek Harness 对话确认基本流程。
2. 设置切换到新底座，新建对话让它仅回复一段文字。
3. 同一对话再问上一轮内容，刷新页面 / 重启 Web 后再续接。
4. 让它读取公开技能说明，再生成小文件到 `outputs/`，确认没有虚构工具执行。
5. 对实际出现的额外权限请求分别拒绝、允许一次；不要使用发布等不可逆动作做初测。
6. 点击停止，确认可立即再发消息；检查断线回放和错误提示。
7. 切换到另一个底座再切回，确认 DeepSeek Harness 的原生会话仍能续接。

首次接入不承诺各底座的专属工具或供应商设置完全等价。
原生 CLI 和协议更新后应重新运行协议测试、完整 Python 测试与前端构建。

## 本次本地验证

2026-10-11，在服务器现有原生登录配置下，Codex 与 OpenCode 均实际完成：
文字回复、保存并续接同一原生会话、正确回忆上一轮内容，以及在临时工作目录通过
真实工具生成文件。测试文件不写入项目，不进行网络操作或平台发布。

自动化回归覆盖协议握手、模型覆盖、授权允许 / 拒绝、停止与超时、子进程回收、
会话隔离、断线继续执行与回放、配置保护以及 Web 底座设置。
2026-10-12，将仅聊天模式整合进统一执行引擎列表后，完整 Python 回归为
818 项通过、9 项跳过；前端 22 项测试通过，生产构建成功。
设置界面另经真实 Chromium 验证输入框样式、深浅色主题、下拉菜单键盘操作、
Escape 关闭层级、悬停与键盘聚焦说明，以及 1440 / 600 / 390 像素布局。
保存接口使用模拟响应，不改用户实际配置；服务重启后确认原有 OpenClaw 底座未切换。
前端 lint 保留两条已有警告，构建另有 bundle 体积提示，不作为功能验收已完成的证明。
Windows 启动入口通过单元测试验证，尚未在真实 Windows 系统做完整登录与对话验收。

2026-10-12，继续验证设置加载、技能目录迁移与原生会话复用：

- 114 个内置技能迁移到 `skills/builtin/`，716 个原有受版本控制文件全部保留。
  技能结构校验与 273 条文档 Python 命令路径校验通过；隔离运行 OpenClaw 同步后，
  114 个技能及共享目录均可读取。运行中的 OpenClaw 工作区只更新未被用户修改的副本，
  不覆盖私人记忆、用户资料或自定义共享脚本。
- Codex 和 OpenCode 均通过真实三轮对话验证：第二轮复用同一进程与原生会话，
  真实工具确认 cwd 为 Easel 根目录并读取 `skills/builtin/social-content/SKILL.md`；
  回收进程后第三轮续接相同原生会话，正确回忆前文。
- 删除浏览器初始化中的过期历史清空逻辑，回归覆盖旧会话、当前会话和断线恢复标记保留。
  页面记录仍保存在浏览器本地，不声称支持跨浏览器同步。
- 真实 Chromium 在 1440 / 900 / 600 / 390 像素宽度下验证左下角“设置”不换行；
  以模拟接口验证底座和模型配置各只加载一次，环境工具仅在进入环境安装页时加载。
- 完整 Python 回归 833 项通过、9 项跳过；前端 26 项测试通过，生产构建成功。
  本轮保留用户自行选择的 Codex 底座，不修改供应商配置，不执行提交或推送。

2026-10-12，恢复 OpenClaw API 配置预览并增加原生模型下拉框：

- 运行中的 Web 实际读取 Codex 7 个模型和 OpenCode 11 个模型，不公开私人模型别名。
  真实 Chromium 验证 OpenClaw / 仅聊天模式的 API 配置预览、未保存底座时的 API
  保存保护，以及两个原生模型下拉框；各自只请求一次列表，未保存用户配置。
  本轮服务器 Chromium 普通点击和截图出现等待超时，界面检查使用强制点击；
  这不是对普通鼠标交互或小红书 App 扫码确认的完整验收。
- 小红书回归覆盖二维码图案尺寸、扫码后不换码、维护页与未知校验结果、
  创作平台真实账号标识与账号接口、过期校验丢弃和前后端缓存失效。
  服务端账号接口在当前持久化会话返回登录过期，但这不能单独证明首页会话已退出；
  实际 App 扫码与确认仍需用户验收，不承诺解除平台维护或服务器出口风控。
- 完整 Python 回归 881 项通过、9 项跳过；前端 33 项测试通过，生产构建成功。
  lint 保留两条已有警告，构建有 bundle 体积提示。README 未修改，未提交或推送。

持久化聊天状态与恢复见 [任务恢复说明](agent-run-store.md)。API 直连及所有执行引擎均只恢复已保存的状态与结果；结果未知时不会自动重新发送提示词或重放工具。Hermes 的 `session/load` 失败时不会自动创建替代会话。
