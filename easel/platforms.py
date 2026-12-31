"""发布平台规格单一真源（agent API 与前端 `PublishPage.tsx` 的平台常量对齐）。

前端 `web/frontend/src/components/PublishPage.tsx` 的 ``PLATFORMS`` /
``PUBLISHABLE`` / ``MEDIA_REQUIRED`` / ``VIDEO_ONLY`` 是同一份数据的另一侧；
``tests/test_agent_api.py`` 会比对两侧一致，避免漂移。
"""
from __future__ import annotations

import copy

# 字段说明：
#   id/label        平台标识与中文名（与 web/app.py 的 LOGIN_RUNNERS 键对齐）
#   titleLimit      标题字数上限（None = 无单独标题限制）
#   bodyLimit       正文/描述字数上限
#   mediaRequired   必须附带图片或视频才能发布
#   videoOnly       只能发布视频（图文链路不可用）
#   publishable     有后端 publisher，可一键发布
#   draft           支持「存草稿」（仅今日头条）
#   hint            给模型/用户看的平台规则提示
PLATFORMS: list[dict] = [
    {"id": "xiaohongshu", "label": "小红书", "titleLimit": 20, "bodyLimit": 1000,
     "mediaRequired": True, "videoOnly": False, "publishable": True, "draft": False,
     "hint": "标题≤20，正文≤1000，重情绪+话题标签"},
    {"id": "douyin", "label": "抖音", "titleLimit": 55, "bodyLimit": 55,
     "mediaRequired": True, "videoOnly": True, "publishable": True, "draft": False,
     "hint": "文案≤55，前几字是钩子"},
    {"id": "kuaishou", "label": "快手", "titleLimit": 30, "bodyLimit": 1000,
     "mediaRequired": True, "videoOnly": False, "publishable": True, "draft": False,
     "hint": "视频或图片(图文)，标题≤30，需附媒体"},
    {"id": "weixin-channels", "label": "视频号", "titleLimit": None, "bodyLimit": 1000,
     "mediaRequired": True, "videoOnly": True, "publishable": True, "draft": False,
     "hint": "需附视频，短描述+话题标签，微信扫码登录"},
    {"id": "zhihu", "label": "知乎", "titleLimit": None, "bodyLimit": 5000,
     "mediaRequired": False, "videoOnly": False, "publishable": True, "draft": False,
     "hint": "长文/回答，讲清逻辑"},
    {"id": "juejin", "label": "掘金", "titleLimit": 100, "bodyLimit": 20000,
     "mediaRequired": False, "videoOnly": False, "publishable": True, "draft": False,
     "hint": "技术文章（Markdown），标题≤100；发布默认分类，标签需掘金已有标签"},
    {"id": "bilibili", "label": "B站", "titleLimit": 80, "bodyLimit": 2000,
     "mediaRequired": True, "videoOnly": True, "publishable": True, "draft": False,
     "hint": "需附视频，标题≤80、简介≤2000，默认投「知识」分区"},
    {"id": "toutiao", "label": "今日头条", "titleLimit": 30, "bodyLimit": 10000,
     "mediaRequired": False, "videoOnly": False, "publishable": True, "draft": True,
     "hint": "图文长文，标题≤30 字，话题≤5 个；附件图片插进正文，可存草稿"},
    {"id": "wechat-oa", "label": "公众号", "titleLimit": 64, "bodyLimit": 20000,
     "mediaRequired": True, "videoOnly": False, "publishable": True, "draft": False,
     "hint": "图文文章，正文用 Markdown，首图作封面，发到草稿箱；需先在账号页「登录公众号后台」扫码"},
    {"id": "twitter-x", "label": "推特 X", "titleLimit": None, "bodyLimit": 280,
     "mediaRequired": False, "videoOnly": False, "publishable": True, "draft": False,
     "hint": "标题与正文合并，最终长度以 X 校验为准；可附 1 图或 1 视频；窗口登录需要运行 Easel 的电脑有图形桌面及外网连接"},
]

PLATFORM_IDS: tuple[str, ...] = tuple(p["id"] for p in PLATFORMS)
_BY_ID: dict[str, dict] = {p["id"]: p for p in PLATFORMS}


def platform_spec(platform: str) -> dict | None:
    """返回平台的只读拷贝（找不到返回 None）。"""
    spec = _BY_ID.get(platform)
    return copy.deepcopy(spec) if spec else None


def platform_list() -> list[dict]:
    """返回全部平台规格的拷贝。"""
    return copy.deepcopy(PLATFORMS)


def media_required_ids() -> set[str]:
    return {p["id"] for p in PLATFORMS if p["mediaRequired"]}


def video_only_ids() -> set[str]:
    return {p["id"] for p in PLATFORMS if p["videoOnly"]}
