"""Timing specs for automation tasks (evaluated in the server's local time).

Supported shapes:
  {"kind": "daily", "time": "08:00"}
  {"kind": "weekly", "days": ["mon", "wed"], "time": "09:00"}
  {"kind": "interval", "minutes": 60}
  {"kind": "cron", "expression": "0 9 * * 1-5"}
"""
from __future__ import annotations

from datetime import datetime, timedelta
import re

WEEKDAY_NAMES = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
_WEEKDAY_CN = "一二三四五六日"
_TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})$")


def _parse_time(value) -> tuple[int, int]:
    if not isinstance(value, str):
        raise ValueError("时间格式应为 HH:MM")
    match = _TIME_RE.match(value.strip())
    if not match:
        raise ValueError("时间格式应为 HH:MM")
    hour, minute = int(match.group(1)), int(match.group(2))
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError("时间超出范围")
    return hour, minute


def _parse_days(value) -> list[int]:
    if isinstance(value, str):
        raw_items = [part.strip() for part in value.split(",") if part.strip()]
    elif isinstance(value, list):
        raw_items = value
    else:
        raise ValueError("每周任务至少需要选择一天")
    if not raw_items:
        raise ValueError("每周任务至少需要选择一天")
    days: list[int] = []
    for item in raw_items:
        if isinstance(item, bool):
            raise ValueError("无法识别的星期")
        if isinstance(item, int) and 0 <= item <= 6:
            day = item
        elif isinstance(item, str):
            key = item.strip().lower()[:3]
            if key not in WEEKDAY_NAMES:
                raise ValueError(f"无法识别的星期：{item}")
            day = WEEKDAY_NAMES[key]
        else:
            raise ValueError("无法识别的星期")
        if day not in days:
            days.append(day)
    return sorted(days)


def _cron_field(part: str, low: int, high: int, *, wrap_zero: bool = False) -> set[int]:
    values: set[int] = set()
    if not part.strip():
        raise ValueError("Cron 字段为空")
    for token in part.split(","):
        token = token.strip()
        if not token:
            raise ValueError("Cron 字段为空")
        step = 1
        base = token
        if "/" in token:
            base, raw_step = token.split("/", 1)
            if not raw_step.isdigit() or int(raw_step) <= 0:
                raise ValueError("Cron 步长无效")
            step = int(raw_step)
        if base == "*":
            start, end = low, high
        elif "-" in base:
            left, right = base.split("-", 1)
            if not (left.isdigit() and right.isdigit()):
                raise ValueError("Cron 范围无效")
            start, end = int(left), int(right)
        elif base.isdigit():
            start = int(base)
            end = high if step != 1 else start
        else:
            raise ValueError("Cron 字段无效")
        upper = high + 1 if wrap_zero else high
        if start < low or end > upper or start > end:
            raise ValueError("Cron 数值超出范围")
        values.update(range(start, end + 1, step))
    if wrap_zero and 7 in values:
        values.discard(7)
        values.add(0)
    return values


def _parse_cron(expression: str) -> dict:
    if not isinstance(expression, str) or len(expression.split()) != 5:
        raise ValueError("Cron 表达式需要 5 段（分 时 日 月 周）")
    minute_s, hour_s, day_s, month_s, dow_s = expression.split()
    return {
        "minute": _cron_field(minute_s, 0, 59),
        "hour": _cron_field(hour_s, 0, 23),
        "day": _cron_field(day_s, 1, 31),
        "month": _cron_field(month_s, 1, 12),
        "dow": _cron_field(dow_s, 0, 7, wrap_zero=True),
        "day_any": day_s.strip() == "*",
        "dow_any": dow_s.strip() == "*",
    }


def validate_timing(timing) -> dict:
    """Validate and normalize a timing spec; raises ValueError with a user-facing message."""
    if not isinstance(timing, dict):
        raise ValueError("定时配置格式无效")
    kind = str(timing.get("kind", "")).strip().lower()
    if kind == "daily":
        hour, minute = _parse_time(timing.get("time", ""))
        return {"kind": "daily", "time": f"{hour:02d}:{minute:02d}"}
    if kind == "weekly":
        days = _parse_days(timing.get("days"))
        hour, minute = _parse_time(timing.get("time", ""))
        return {"kind": "weekly", "days": days, "time": f"{hour:02d}:{minute:02d}"}
    if kind == "interval":
        minutes = timing.get("minutes")
        if isinstance(minutes, bool) or not isinstance(minutes, (int, float)):
            raise ValueError("间隔分钟数无效")
        if not 1 <= minutes <= 7 * 24 * 60:
            raise ValueError("间隔分钟数需在 1 到 10080 之间")
        if int(minutes) != minutes:
            raise ValueError("间隔分钟数必须为整数")
        return {"kind": "interval", "minutes": int(minutes)}
    if kind == "cron":
        expression = " ".join(str(timing.get("expression", "")).split())
        _parse_cron(expression)
        return {"kind": "cron", "expression": expression}
    raise ValueError("定时类型仅支持 daily / weekly / interval / cron")


def next_run_at(timing: dict, after: datetime) -> datetime:
    """First occurrence strictly after ``after`` (naive local datetime)."""
    normalized = validate_timing(timing)
    kind = normalized["kind"]
    if kind == "interval":
        return after + timedelta(minutes=normalized["minutes"])
    if kind == "daily":
        hour, minute = (int(part) for part in normalized["time"].split(":"))
        candidate = after.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if candidate <= after:
            candidate += timedelta(days=1)
        return candidate
    if kind == "weekly":
        hour, minute = (int(part) for part in normalized["time"].split(":"))
        for offset in range(0, 8):
            day = after + timedelta(days=offset)
            if day.weekday() in normalized["days"]:
                candidate = day.replace(hour=hour, minute=minute, second=0, microsecond=0)
                if candidate > after:
                    return candidate
        raise ValueError("每周定时无法计算下一次执行时间")
    spec = _parse_cron(normalized["expression"])
    candidate = (after + timedelta(minutes=1)).replace(second=0, microsecond=0)
    limit = candidate + timedelta(days=366)
    while candidate <= limit:
        if (candidate.minute in spec["minute"] and candidate.hour in spec["hour"]
                and candidate.month in spec["month"]):
            day_match = candidate.day in spec["day"]
            dow_match = candidate.weekday() in spec["dow"]
            if spec["day_any"] and spec["dow_any"]:
                matched = True
            elif spec["day_any"]:
                matched = dow_match
            elif spec["dow_any"]:
                matched = day_match
            else:
                matched = day_match or dow_match
            if matched:
                return candidate
        candidate += timedelta(minutes=1)
    raise ValueError("Cron 表达式在未来一年内没有匹配时间")


def describe_timing(timing: dict) -> str:
    """Human-readable Chinese summary for the UI."""
    normalized = validate_timing(timing)
    kind = normalized["kind"]
    if kind == "daily":
        return f"每天 {normalized['time']}"
    if kind == "weekly":
        days = "、".join(f"周{_WEEKDAY_CN[day]}" for day in normalized["days"])
        return f"每{days} {normalized['time']}"
    if kind == "interval":
        minutes = normalized["minutes"]
        if minutes % 60 == 0 and minutes >= 60:
            return f"每 {minutes // 60} 小时"
        return f"每 {minutes} 分钟"
    return f"Cron: {normalized['expression']}"
