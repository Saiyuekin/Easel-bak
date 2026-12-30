# 自动化任务（定时调度）

Easel 的「自动化」页面把需要定时执行的工作（热点扫描、每日选题、写作评估、进度巡检、计划安排、自定义任务）
交给后台调度进程触发，由 DeepSeek Harness（或当前配置的其它 Agent 引擎）在独立子进程中执行。

架构分两层：

- **状态层**：`outputs/_automation/automation.db`（SQLite）保存任务、运行记录与调度进程心跳，Web 页面与调度进程共享同一份数据。
- **调度层**：`easel scheduler` 进程（Python，同一虚拟环境）按 tick 轮询到期任务，并以子进程方式启动
  `python -m easel.automation.runner --run-id <id>` 执行每次运行。Web 进程只负责页面/API 与状态展示。

## 任务类型

| 类型 id | 名称 | 说明 | 配置字段 |
|---|---|---|---|
| `daily-topics` | 每日选题流水线 | 热点扫描 → 选题七维评分 → 过线选题试写 → 试写评分与合规检查 → 生成决策报告 | `persona`、`platforms`、`topic_count`、`min_score`、`draft_count` |
| `hot-scan` | 热点扫描 | 抓取指定平台热点榜并输出简报（不做深评/试写） | `platforms` |
| `writing-eval` | 写作评估 | 评估 `outputs/` 下最近草稿/文章的互动潜力与合规质量 | `persona`、`platforms` |
| `progress-check` | 进度巡检 | 检查内容日历 `_schedule.json`、选题库 `_ideas.json` 与最近运行，汇总待办/逾期项 | `persona` |
| `plan-schedule` | 计划安排 | 生成未来若干天的选题与发布排期建议 | `persona`、`platforms`、`days` |
| `custom` | 自定义任务 | 按自定义提示词执行（结果写入本次运行目录的 `report.md`） | `prompt` |

每种任务可同时创建多条并各自启用/停用，互不影响；每次运行的结果写入
`outputs/_automation/runs/<run_id>/`（`report.md` 为最终报告，`agent-output.md`、`run.log` 及技能产物同目录）。

## 定时设置（多层调度）

任务 `timing` 支持四种形式（使用服务器本地时间）：

| 形式 | 示例 | 说明 |
|---|---|---|
| 每天 | `{"kind": "daily", "time": "08:00"}` | 每天固定时刻 |
| 每周 | `{"kind": "weekly", "days": ["mon", "wed"], "time": "09:00"}` | 指定星期几（`mon`…`sun` 或 0-6） |
| 固定间隔 | `{"kind": "interval", "minutes": 60}` | 1~10080 分钟 |
| Cron | `{"kind": "cron", "expression": "0 9 * * 1-5"}` | 5 段：分 时 日 月 周（`*`、列表、范围、步长） |

多条任务可以按不同频率同时运行（例如每天 08:00 选题流水线 + 每 2 小时热点扫描 + 每周一进度巡检）。
若调度进程在某个触发点不在线，下一次 tick 会补跑最近一次错过的触发（同一周期只补一次），随后恢复原周期；
同一任务同一时刻最多一个运行（`max_instances=1`），其余排队。

## 通知

每次运行的 `report.md` 会作为通知正文（默认截断到约 1800 字，可通过 `notify.max_chars` 调整），
通过内置 `skill-publish-notify/scripts/notify.py` 发送：

```json
{
  "notify": {
    "channel": "wecom",
    "webhook_env": "EASEL_NOTIFY_WEBHOOK",
    "on_failure": true
  }
}
```

- `channel`：`wecom`（企业微信群机器人）、`feishu`、`dingtalk`、`slack`、`generic`（任意 webhook）、`telegram`
  （需 `token`/`token_env` 与 `chat_id`/`chat_id_env`）；
- 优先使用 `webhook_env` 指定的环境变量（读取进程环境或项目 `.env`）；也可以直接填 `webhook`
  （不推荐把密钥写进任务配置）；
- `dingtalk` 加签可在任务配置里填 `secret_env`；
- 失败的运行默认也会推送一条简短失败通知（`on_failure: false` 可关闭）。

`.env` 示例：

```dotenv
EASEL_NOTIFY_WEBHOOK=https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=REPLACE_ME
```

## 调度进程形态（同一套代码）

### Sidecar（默认，本地 / 单机部署）

`easel web` 启动时会在后台拉起 `python -m easel.automation.scheduler` 子进程，退出时回收；子进程异常退出会退避重启。
如果项目锁已被独立调度进程占用（退出码 3），sidecar 静默退出，不会重复调度。

关闭 sidecar：`easel web --scheduler off`，或设置 `EASEL_SCHEDULER=off`（`EASEL_SCHEDULER` 支持 `off` / `sidecar`）。

### 独立进程（生产推荐）

把调度器作为 systemd 服务与 Web 分开运行；Web 部署/重启不影响调度器与在跑任务：

```ini
# /etc/systemd/system/easel-scheduler.service
[Unit]
Description=Easel Automation Scheduler
After=network.target

[Service]
Type=simple
User=youruser
WorkingDirectory=/opt/Easel
ExecStart=/opt/Easel/.venv/bin/easel scheduler
# 重启/更新调度器时不误杀正在执行的自动化运行子进程
KillMode=process
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now easel-scheduler
```

调度器与 sidecar 通过 `outputs/_automation/scheduler.lock` 互斥，只会有一个调度进程实际 tick。
Web 页面顶部显示调度进程在线状态（依据 `scheduler_state.heartbeat_at`，90 秒无心跳视为离线）。

### 系统定时器兜底（可选）

不使用常驻进程时，也可以用 systemd timer / cron 每分钟调用一次 `easel automation tick`（SQLite 原子领取保证不会与其它触发重复）：

```ini
# easel-automation.timer
[Unit]
Description=Easel automation tick

[Timer]
OnCalendar=*:*:00
Persistent=true

[Install]
WantedBy=timers.target
```

## 执行与安全

- 每次运行是独立子进程（`easel.automation.runner`），dsh 崩溃/超时不会拖死 Web 或调度进程；
- 引擎：使用当前配置的 Agent 底座；若当前是「仅聊天模式」则回退到 DeepSeek Harness；未安装则本次运行失败并记录原因；
- 权限：`workspace-write` 沙箱；无人值守时自动选择 `allow_once`（允许一次）类授权，不会自动批准系统级操作；
- 运行环境强制 `EASEL_PUBLISH_MODE=manual`，自动化任务不会自动发布或修改账号状态；
- 单次运行默认超时 1800 秒（`config.timeout_seconds` 可在 60~7200 调整）；调度器兜底回收超时运行；
- 运行记录存于 SQLite（`runs` 表），超过超时时间的 `running` 记录会被标记 `timeout`。

## 命令行

```bash
easel web                         # 默认自动启动 sidecar 调度器
easel web --scheduler off         # 不启动 sidecar（由独立 scheduler 服务负责）
easel scheduler                   # 前台运行调度进程（独立服务用）
easel automation list             # 列出任务
easel automation trigger <task>   # 手动排队运行一次任务
easel automation tick             # 执行一次到期检查（供系统定时器调用）
easel automation run --run-id <id>  # 执行指定运行记录（调度器内部调用）
```

## Web API

页面已封装，以下接口同时可用于脚本：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/automation/status` | 调度进程心跳、任务类型元数据、通知渠道、平台列表 |
| GET/POST | `/api/automation/tasks` | 任务列表 / 新建任务 |
| PUT/DELETE | `/api/automation/tasks/{id}` | 修改 / 删除任务 |
| POST | `/api/automation/tasks/{id}/run` | 手动排队运行一次 |
| GET | `/api/automation/runs` | 运行记录列表（可按 `task_id` 过滤） |
| GET | `/api/automation/runs/{run_id}` | 运行详情（含 `report.md` 内容与日志尾部） |

## 页面使用

工作台子导航 →「自动化」：

1. 顶部显示调度进程在线状态与「+ 新建自动化任务」；
2. 任务卡片显示类型、定时描述、下次/上次运行时间与状态，支持立即运行、编辑、启用/停用、删除；
3. 新建/编辑表单：任务名称、类型、定时方式（每天/每周/间隔/Cron）、画像、平台、数量/分数线、
   通知渠道与 webhook 环境变量名、是否失败通知、是否启用；
4. 下方「最近运行记录」可查看每次运行的状态、错误、生成报告与日志尾部。
