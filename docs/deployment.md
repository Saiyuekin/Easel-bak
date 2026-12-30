# 部署、更新与一键安装

线上部署统一使用 `deepseek` 分支。前端构建产物 `web/frontend/dist/` 已随分支提交，**部署机不需要 Node 构建前端**；
`easel web` 默认会随进程拉起 sidecar 自动化调度器（`easel-scheduler` 独立服务方式见下文）。

## 一、一键安装（全新机器）

在部署机上以普通用户（有 sudo 权限）执行：

```bash
git clone -b deepseek https://github.com/Saiyuekin/Easel.git /opt/Easel
cd /opt/Easel
bash scripts/deploy.sh install --dir /opt/Easel --port 7860
```

`deploy.sh install` 会依次：

1. 复用/克隆 `deepseek` 分支（可传 `--repo` / `--branch` 指向自己的仓库）；
2. 创建 `.venv` 并执行 `bash setup.sh --dsh`（安装 Python/Web 依赖、Node 与 `@deepseek-ai/dsh`、Playwright Chromium 等）；
3. 生成并启用 systemd 服务：
   - `easel-web.service`：`.venv/bin/easel web --port 7860 --scheduler off`（Web 单独运行，`Restart=always`）
   - `easel-scheduler.service`：`.venv/bin/easel scheduler`（独立调度进程，`Restart=always`）
4. 启动服务并做健康检查（`/api/status` + 调度进程心跳 `/api/automation/status`）。

没有 systemd 的环境（容器/精简系统）可加 `--no-service`，安装完依赖后手动运行 `.venv/bin/easel web`
（默认自带 sidecar 调度器，无需单独启动调度器）。

> 也可以用仓库自带的一键安装脚本 `bash setup.sh` 只安装应用（不注册服务），再执行
> `bash scripts/deploy.sh install-service` 补装 systemd 服务。

安装完成后请配置模型与密钥（在 Web「设置 → 模型配置 → 对话与脚本」填写统一模型配置，
会自动同步到 DeepSeek Harness；也可用 `dsh web` → 设置 → 模型，或参考
[agent-harnesses](agent-harnesses.md)），以及自动化任务的通知 webhook（项目 `.env` 中设置
`EASEL_NOTIFY_WEBHOOK`，见 [automation](automation.md)）。

## 二、日常更新并生效（推荐）

```bash
cd /opt/Easel
bash scripts/deploy.sh update
```

`deploy.sh update` 流程：

1. 切换到 `deepseek` 分支（当前若在其他分支）；
2. 检查工作区无未提交改动（有改动会中止，避免覆盖本地修改）；
3. `git fetch origin` + `git merge --ff-only origin/deepseek` 快进到最新提交；
4. 如果 `pyproject.toml` / `setup.py` / `requirements*.txt` 有变更，自动执行 `.venv/bin/pip install -e .`；
5. `systemctl restart easel-web easel-scheduler` 使新代码生效；
6. 健康检查：`/api/status` 就绪 + `/api/automation/status` 调度进程在线。

可选参数：`--dir DIR`（仓库目录）、`--branch BRANCH`、`--port PORT`、`--no-restart`（只拉代码不重启）。
更新前会把上一个提交写入 `outputs/_deploy/previous_commit`，出问题可执行 `bash scripts/deploy.sh rollback` 回滚代码并重启。

### 如果不用 systemd（手动/容器运行）

直接重启 `easel web` 进程（例如 `Ctrl+C` 后重新执行 `.venv/bin/easel web`，或容器重启）。新进程启动时会自动：
- 加载新的 `web/frontend/dist`（无需再 `npm run build`）；
- 重新拉起 sidecar 自动化调度器（或让位给已有的独立调度器）；
- 调度任务的 SQLite 状态在 `outputs/_automation/automation.db`，重启不丢失。

### 关于 `easel web` 的自动安装/自动更新（首次部署后常被问到）

- `easel web` 启动时，若检测到没装 dsh 会后台自动安装 latest 版本（`EASEL_AUTO_INSTALL_DSH=0` 可关闭）；
- 设置页「Agent 底座」支持页面安装/更新/卸载引擎 CLI（`/api/settings/harness/...`），
  每次打开设置会查询 npm latest，有新版会显示「发现新版本」与「更新到 x.y.z」；
- 这些都不需要重启 Web（安装完成后点「重新读取」即可）；**更新 Easel 自身代码**才需要重启 Web（`deploy.sh update` 已包含）。

## 界面运维（设置 → 更多设置 → 更新与运维）

Web 设置页的「更多设置」里提供与 `deploy.sh` 等价的运维面板：

- **状态**：当前分支/提交与提交说明、工作区是否有未提交改动、落后远端提交数、上次可回滚提交；
  `easel-web` / `easel-scheduler` 服务状态与自动化调度进程心跳；
- **检查更新**（`POST /api/deploy/check`）：`git fetch origin <当前分支>` 并显示落后提交数；
- **拉取最新并重启**（`POST /api/deploy/update`）：快进合并、`pyproject.toml` 变更时自动 `pip install -e .`、
  触发 `systemctl --no-block restart` 重启调度器与 Web；页面会在 Web 重启期间自动重连并轮询操作结果；
- **重启服务**（`POST /api/deploy/restart`）、**回滚上一版本**（`POST /api/deploy/rollback`，使用
  `outputs/_deploy/previous_commit`）；
- **查看日志**（`GET /api/deploy/logs`）：`journalctl -u easel-web -u easel-scheduler` 最近 200 行，支持实时刷新。

权限说明：Web 服务以普通用户运行时，页面触发的 `systemctl restart` 通过
`sudo -n /usr/bin/systemctl --no-block restart easel-web.service` 执行。`deploy.sh install-service`
会自动写入 `/etc/sudoers.d/easel-deploy`，仅放行这两条重启命令（`visudo -cf` 校验后安装，权限 0440）。
若是旧版本安装的服务（没有该 sudoers 规则），页面操作会提示缺少权限；重新执行
`bash scripts/deploy.sh install-service` 即可补上，或继续使用命令行 `bash scripts/deploy.sh restart`。
没有 systemd 的环境下页面仍可查看状态/检查更新/拉取代码，但重启需手动进行（页面会提示）。

## 三、代码与运行数据分离（更新不影响使用）

**原则：Git 只跟踪程序代码；所有配置、账号、产物与任务状态都在被忽略的路径或仓库之外，`update` / `rollback` 只改写被跟踪文件，不会触碰运行数据。**

| 类别 | 位置 | 是否入库 | 说明 |
|---|---|---|---|
| 程序代码 / 技能 / 前端构建 | 仓库根（`easel/`、`web/`、`skills/builtin/`、`web/frontend/dist/` 等） | ✅ 跟踪 | `update`/`rollback` 只改这些 |
| 模型与通知配置、密钥 | 项目根 `.env` | 忽略 | `git pull`/`reset` 不改；systemd 通过 `EnvironmentFile` 注入 |
| 内容产物、会话、登录状态、图标、发布记录、日历/选题、自动化任务库 | `outputs/**`（默认 `<项目根>/outputs`，可用 `EASEL_OUTPUTS_DIR` / `EASEL_DATA_DIR` 改到仓库外，见下） | 忽略 | 更新/回滚完全保留 |
| 用户账号画像 | `profiles/<画像>/`（仅 `_template/` 入库） | 忽略 | 更新/回滚保留 |
| 热点数据源等本地配置 | `config/trend-sources.json`、`config/trend-collectors/` | 忽略 | 保留 |
| 第三方凭证写在技能目录下的文件 | 如 `skills/builtin/skill-wechat-publisher/wechat-publisher.yaml`、`cookies.json` | 被 `.gitignore` 忽略 | 即使路径在 `skills/` 下也不会被更新覆盖 |
| 浏览器登录态目录 | `~/.easel-browser-profiles`（仓库外） | — | 各平台登录会话，不在仓库内 |
| dsh 配置与凭证 | `~/.dsh/`（`$DSH_HOME`，仓库外） | — | 模型/Key 配置 |
| 虚拟环境 | `.venv/`、`node_modules/` | 忽略 | `pip install -e .` 仅在依赖清单变化时执行 |

更新 / 回滚对运行中的影响与保护：

- **正在执行的自动化任务不会被重启打断**：`easel-scheduler.service` 设置了 `KillMode=process`（systemd 只重启调度主进程，不杀其 runner 子进程）；runner 继续执行并把结果写回 SQLite，新调度器启动后照常接管；Web 页面状态不丢。
- **`update` / `rollback` 遇到被跟踪文件的本地改动会中止**（工作区 dirty 检查），不会覆盖本地修改；未跟踪 / 被忽略文件（`outputs/`、`.env`、`profiles/` 等）不受 `merge --ff-only` / `reset --hard` 影响。
- **Web 重启会中断正在进行的对话请求**（SSE 连接断开），历史已落库，刷新页面后可继续；更新面板确认框会提示这一点。恢复后页面自动重连并显示操作结果。
- **重新安装（保留数据）**：不建议删除整个目录重来。原地重装直接 `cd /opt/Easel && bash setup.sh`（幂等，重装依赖、不动 `outputs/`、`.env`、`profiles/`）或 `bash scripts/deploy.sh install`（会复用已有仓库与数据并重装服务）；
  若必须迁到新目录：拷贝 `outputs/`、`profiles/`、`.env`、`config/trend-*.json`，以及仓库外的 `~/.dsh`、`~/.easel-browser-profiles`。

## 三、Windows 本机更新

```powershell
cd D:\Workspaces\WriterSolutions\Easel
git pull origin deepseek
# 若 pyproject.toml 变了：
.venv\Scripts\python.exe -m pip install -e .
```
然后重启 `easel web` / `.venv\Scripts\easel.exe web` 即可（`.venv\Scripts\easel.exe web` 默认也会自动启动 sidecar 调度器）。
全新安装用仓库根目录的 `setup.ps1`（一键安装依赖、dsh、前端、Chromium 等），再手动启动 `easel web`。

### 自定义 outputs 目录（仓库外数据目录）

默认（未配置时）`outputs/` 位于 Easel 项目根下，即 `<Easel>/outputs`（例如 `/root/easel/outputs`）。
可通过项目 `.env` 配置到仓库外的独立数据目录（`easel web`、CLI、自动化任务、技能脚本、部署运维统一生效）：

```dotenv
# 指定 outputs 目录（绝对路径，或相对 Easel 项目根的路径）
EASEL_OUTPUTS_DIR=/srv/easel-data/outputs
# 也可以只给数据根目录，Easel 使用 <EASEL_DATA_DIR>/outputs：
# EASEL_DATA_DIR=/srv/easel-data
```

- 优先级：`EASEL_OUTPUTS_DIR` > `EASEL_DATA_DIR` > 默认 `<Easel>/outputs`；`.env` 或进程环境变量均可，命令直接运行时也会读取项目 `.env`；
- Web（`easel web`）、自动化调度/runner、CLI（`easel doctor/ping/skill`）、部署运维面板与技能脚本（`skills/shared/scripts/output_paths.py`）都读取同一配置；Agent 子进程通过 `EASEL_OUTPUTS_DIR` 继承；

**权限与用户组（具体做法）**

> ⚠️ 不建议放在 `/root` 下：`/root` 目录默认权限 `700`（只有 root 能进入），非 root 的服务用户即使拥有 `/root/easel-data` 也无法访问。
> 推荐 `/srv/easel-data/outputs`、`/var/lib/easel/outputs` 或 `/home/<服务用户>/easel-data/outputs`。

单用户部署（服务用户 `easel` 独占，最简单）：

```bash
sudo mkdir -p /srv/easel-data/outputs
sudo chown -R easel:easel /srv/easel-data
sudo chmod 750 /srv/easel-data /srv/easel-data/outputs
# 目录内新建文件沿用默认 umask（022 → 644）；如需更严格可在 systemd 单元加 UMask=0027
```

多用户 / 共享用户组（例如运维、备份脚本需要同组读写）：

```bash
sudo groupadd --system easel
sudo usermod -aG easel easel          # 把运行 Easel 的服务用户加入 easel 组
sudo install -d -m 2775 -o easel -g easel /srv/easel-data/outputs   # 2xxx = setgid，子目录自动继承组
sudo chgrp -R easel /srv/easel-data
sudo find /srv/easel-data -type d -exec chmod 2775 {} +
sudo find /srv/easel-data -type f -exec chmod 660 {} +
# 修改附加组后需重启 easel-web / easel-scheduler 服务（systemd 重新加载用户组）
```

在项目 `.env` 写入配置并重启服务后验证：

```bash
# 以服务用户验证目录可写（应输出 ok）
sudo -u easel test -w /srv/easel-data/outputs && echo ok
# 验证配置解析结果（在项目根、使用项目 venv）
.venv/bin/python -c "from easel.paths import outputs_dir; print(outputs_dir())"
# 应输出 /srv/easel-data/outputs
```

- 迁移已有数据：停止服务后把原 `<Easel>/outputs/` 的内容移动到新目录（保留 `_automation/automation.db`、`_sessions/`、`_login/`、`_schedule.json` 等），再配置 `.env` 并启动；
- `outputs/` 本就不在 Git 中，移到仓库外后 `deploy.sh update`、回滚与界面「更新与运维」照常工作，不会触碰数据；
- 浏览器登录态目录 `~/.easel-browser-profiles` 与 dsh 配置 `~/.dsh` 不在 `outputs/` 下，仍使用各自默认位置。

## 四、常用运维命令

```bash
bash scripts/deploy.sh status            # 服务状态 + Web 健康检查 + 调度进程心跳
bash scripts/deploy.sh logs -f           # 跟踪 easel-web / easel-scheduler 日志（journalctl）
bash scripts/deploy.sh restart           # 仅重启 Web 与调度服务并健康检查
bash scripts/deploy.sh install-service   # 重新生成/更新 systemd 服务（例如改了端口后）
bash scripts/deploy.sh rollback          # 回滚到上次 update 之前的提交并重启
```

systemd 服务单元默认内容（`install-service` 生成到 `/etc/systemd/system/`）：

```ini
# easel-web.service
[Unit]
Description=Easel Web Workbench
After=network.target
[Service]
Type=simple
User=youruser
WorkingDirectory=/opt/Easel
Environment=EASEL_ROOT=/opt/Easel
Environment=PYTHONUNBUFFERED=1
EnvironmentFile=-/opt/Easel/.env
ExecStart=/opt/Easel/.venv/bin/easel web --port 7860 --scheduler off
Restart=always
RestartSec=3
[Install]
WantedBy=multi-user.target
```

```ini
# easel-scheduler.service
[Unit]
Description=Easel Automation Scheduler
After=network.target
[Service]
Type=simple
User=youruser
WorkingDirectory=/opt/Easel
Environment=EASEL_ROOT=/opt/Easel
Environment=PYTHONUNBUFFERED=1
EnvironmentFile=-/opt/Easel/.env
ExecStart=/opt/Easel/.venv/bin/easel scheduler
# 重启/更新调度器时不误杀正在执行的自动化运行子进程
KillMode=process
Restart=always
RestartSec=5
[Install]
WantedBy=multi-user.target
```

`.env` 中的配置（模型网关、`EASEL_NOTIFY_WEBHOOK`、`EASEL_EXTRA_HOSTS` 等）通过 `EnvironmentFile` 注入服务；
`outputs/`、`profiles/`、`.env` 等运行数据不在 Git 中，`git pull` / `rollback` 不会影响它们。

## 五、升级排障

- **`git merge --ff-only` 失败**：本地与 `origin/deepseek` 分叉（一般是有本地提交或历史被改写过）；
  检查 `git log --oneline -5`，必要时 `git reset --hard origin/deepseek`（会丢弃本地代码改动；`outputs/` 不受影响）。
- **健康检查失败**：`bash scripts/deploy.sh logs` 查看 `easel-web` 日志；常见原因是依赖未安装
  （重新 `bash setup.sh`）或端口被占用、`.env` 中 `EASEL_PORT` 与 `--port` 冲突。
- **调度进程未在线**：确认 `easel-scheduler.service` 处于 active；若用独立调度服务，Web 的 `--scheduler off` 必须保留，
  避免 sidecar 与独立服务并存（脚本已默认处理，项目锁 `outputs/_automation/scheduler.lock` 也会互斥）。
