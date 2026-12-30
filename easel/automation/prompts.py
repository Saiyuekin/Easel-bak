"""Task-kind metadata and prompt builders for background automation runs."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from easel.paths import outputs_dir
from easel.persona import load_profile_text

PLATFORM_LABELS = {
    "xiaohongshu": "小红书",
    "douyin": "抖音",
    "zhihu": "知乎",
    "bilibili": "B站",
    "weibo": "微博",
    "toutiao": "今日头条",
    "wechat": "公众号",
}

KINDS: dict[str, dict] = {
    "daily-topics": {
        "label": "每日选题流水线",
        "description": "热点扫描 → 选题评分 → 试写 → 试写评分 → 发出决策通知",
        "fields": ["persona", "platforms", "topic_count", "min_score", "draft_count"],
    },
    "hot-scan": {
        "label": "热点扫描",
        "description": "抓取指定平台的热点榜并输出简报（不做深评与试写）",
        "fields": ["platforms"],
    },
    "writing-eval": {
        "label": "写作评估",
        "description": "对最近草稿/产物做质量与互动潜力评分，给出改进建议",
        "fields": ["persona", "platforms"],
    },
    "progress-check": {
        "label": "进度巡检",
        "description": "检查内容日历、选题库与排期，汇总待办/逾期项",
        "fields": ["persona"],
    },
    "plan-schedule": {
        "label": "计划安排",
        "description": "生成未来一段时间的内容选题与发布排期建议",
        "fields": ["persona", "platforms", "days"],
    },
    "custom": {
        "label": "自定义任务",
        "description": "使用自定义提示词，由 Agent 按说明执行",
        "fields": ["prompt"],
    },
}

DEFAULT_CONFIG: dict = {
    "persona": "",
    "platforms": ["xiaohongshu", "douyin", "zhihu"],
    "topic_count": 3,
    "min_score": 70,
    "draft_count": 2,
    "days": 7,
    "timeout_seconds": 1800,
}

NOTIFY_CHANNELS = ("wecom", "feishu", "dingtalk", "telegram", "slack", "generic")


def default_config(kind: str) -> dict:
    """Return the default config subset relevant to ``kind``."""
    fields = KINDS.get(kind, KINDS["custom"])["fields"]
    config = {}
    for field in fields:
        if field == "prompt":
            continue
        config[field] = DEFAULT_CONFIG.get(field)
    return config


def _int_value(value, default: int, low: int, high: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number))


def _platforms_text(config: dict) -> str:
    raw = config.get("platforms")
    if isinstance(raw, str):
        items = [part.strip() for part in raw.replace("，", ",").split(",") if part.strip()]
    elif isinstance(raw, list):
        items = [str(item).strip() for item in raw if str(item).strip()]
    else:
        items = []
    labels = [PLATFORM_LABELS.get(item, item) for item in items]
    return "、".join(labels) if labels else "未指定平台（按通用社媒平台处理）"


def _persona_block(config: dict) -> str:
    persona = str(config.get("persona") or "").strip()
    if not persona:
        return "未指定账号画像，请按通用创作者视角执行。"
    text = load_profile_text(persona)
    if not text:
        return f"指定了画像「{persona}」，但未找到画像内容，请按通用创作者视角执行。"
    return f"账号画像「{persona}」：\n{text}"


def _header(task: dict, run_dir: Path, now: datetime) -> str:
    kind = task.get("kind", "custom")
    meta = KINDS.get(kind, KINDS["custom"])
    return (
        f"你现在作为 Easel 的后台自动化任务执行（任务名称：{task.get('name', '')}；"
        f"任务类型：{meta['label']}）。本次运行无人值守，不能向用户提问或等待确认。\n"
        f"当前时间：{now.strftime('%Y-%m-%d %H:%M')}（服务器本地时间）。\n"
        f"本次产物目录（绝对路径）：{run_dir}。请把本次所有输出文件写到该目录，不要修改项目其它目录，"
        "不要发布内容、不要修改账号状态或删除已有产物。\n"
        "必须把最终报告写入该目录下的 report.md（Markdown）。\n"
    )


def build_prompt(task: dict, root: Path, run_dir: Path, now: datetime) -> str:
    """Build the full prompt for one automation run of ``task``."""
    config = task.get("config") if isinstance(task.get("config"), dict) else {}
    outputs = outputs_dir(root)
    kind = task.get("kind", "custom")
    meta = KINDS.get(kind, KINDS["custom"])
    header = _header(task, run_dir, now)
    persona = _persona_block(config)

    if kind == "daily-topics":
        platforms = _platforms_text(config)
        topic_count = _int_value(config.get("topic_count"), 3, 1, 10)
        min_score = _int_value(config.get("min_score"), 70, 0, 100)
        draft_count = _int_value(config.get("draft_count"), 2, 1, 5)
        body = f"""## 任务：每日选题流水线

{persona}

目标平台：{platforms}

请按以下步骤执行（使用项目内置技能；每个 SKILL.md 是流程规范，先读取再执行）：

1. **热点发现**：读取并执行 `skills/builtin/skill-trending-topics/SKILL.md`（可结合 `skill-news-intelligence`），
   抓取当前热点并筛选与账号定位相关的候选项。
2. **选题与评分**：按 `skills/builtin/skill-topic-evaluator/SKILL.md` 与
   `skills/shared/scoring-dimensions.md` 的统一七维评分口径，选出 {topic_count} 个候选选题，
   给出各维度得分、总分（百分制）与「做/不做/改方向」建议。
3. **试写**：对总分 ≥ {min_score} 的前 {draft_count} 个选题，按 {platforms} 的平台调性与
   `skills/builtin/social-content/SKILL.md` 等写作技能生成试写稿，逐篇保存到
   `{run_dir}/drafts/` 目录下（每篇一个 .md 文件）。
4. **试写评分**：对每篇试写稿调用 `skills/builtin/skill-post-scorer/scripts/score.py`
   （或按 SKILL.md 流程）给出互动潜力评分，并用 `skills/builtin/skill-quality-gate/SKILL.md`
   做合规与质量检查；若存在高风险或明显低分，请在报告中标注并给出修改建议（可自动改写 1 次再复评）。
5. **产出报告**：
   - `{run_dir}/report.md`：包含今日热点摘要、候选选题表（标题/切入角度/平台/各维得分/总分/建议）、
     试写稿摘要与评分（注明明细文件路径）、最终推荐采纳的选题与理由。
   - `{run_dir}/topics.json`：JSON 数组，每个元素包含
     `title`、`angle`、`platforms`、`scores`（对象）、`total`、`draft_path`、`draft_score`、`recommend`。
"""
    elif kind == "hot-scan":
        platforms = _platforms_text(config)
        body = f"""## 任务：热点扫描

目标平台：{platforms}

请读取并执行 `skills/builtin/skill-trending-topics/SKILL.md`（必要时结合 `skill-news-intelligence`），
抓取上述平台的当前热点榜，输出 `{run_dir}/report.md`：
- 按平台列出 Top 热点（标题、热度/排名（若有）、来源链接（若有））；
- 每条热点用一句话说明与社媒内容创作/账号赛道的结合点；
- 最后给出今日整体热点观察（2-3 条）。

本任务只做热点扫描，不做深度选题评分与试写，不要生成草稿文件。
"""
    elif kind == "writing-eval":
        platforms = _platforms_text(config)
        body = f"""## 任务：写作评估

{persona}

目标平台：{platforms}

请评估项目 `{outputs}` 下最近的写作类产物（草稿/文章 .md/.txt，最多挑选 5 篇最新的，
跳过 `_automation` 目录本身与系统/配置类 JSON）：

1. 每篇按 `skills/builtin/skill-post-scorer/SKILL.md`（可用 `scripts/score.py`）给出互动潜力评分；
2. 每篇按 `skills/builtin/skill-quality-gate/SKILL.md` 做合规与质量检查，列明风险点与等级；
3. 给出按优先级的改进建议与是否需要重写的结论。

输出 `{run_dir}/report.md`（汇总表格 + 逐篇要点）；不要修改被评估的原文件。
"""
    elif kind == "progress-check":
        body = f"""## 任务：进度巡检

{persona}

请只读检查以下数据并汇总待办与异常：

- `{outputs}/_schedule.json`：内容日历/排期（status: idea / draft / scheduled / published）
- `{outputs}/_ideas.json`：选题库（若存在）
- `{outputs}/_automation/runs/`：最近的自动化运行目录（若存在，可看每个 run 的 report.md）

请找出：已排期但已经过期仍未发布的条目、长期停留在 idea/draft 的条目、最近失败的选题或任务，
按优先级列出「待处理事项 + 建议动作 + 涉及文件路径」，写入 `{run_dir}/report.md`。
只读检查，不要修改 `_schedule.json`、`_ideas.json` 或其它现有文件。
"""
    elif kind == "plan-schedule":
        platforms = _platforms_text(config)
        days = _int_value(config.get("days"), 7, 1, 31)
        body = f"""## 任务：计划安排

{persona}

目标平台：{platforms}；规划周期：未来 {days} 天。

请参考 `skills/builtin/skill-content-calendar/SKILL.md`、`skills/builtin/skill-content-strategy/SKILL.md`
与 `skills/shared/pillar-and-cadence.md`，为未来 {days} 天生成一份可执行的选题与发布排期建议
（日期、平台、选题/切入角度、内容形式、发布目的/目标），写入 `{run_dir}/report.md`；
同时可写 `{run_dir}/plan.json`（数组，字段：date/platform/title/angle/format/goal）。

不要直接修改 `{outputs}/_schedule.json`，等待用户在页面上确认采纳。
"""
    else:
        instruction = str(task.get("prompt") or "").strip() or "（未填写自定义说明，请根据任务名称执行。）"
        body = f"""## 自定义任务说明

{instruction}

{persona}

请完成上述任务，并把最终结果写入 `{run_dir}/report.md`（过程产物也放在该目录下）。
"""

    return header + "\n" + body
