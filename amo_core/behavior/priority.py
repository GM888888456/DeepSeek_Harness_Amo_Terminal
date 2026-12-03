# -*- coding: utf-8 -*-
"""固定行为优先级 2026-12-04。

用户定的八层（数字越小越优先）：

    1 用户当前明确请求
    2 当前对话延续
    3 重要情绪 / 关系事件
    4 正在执行的行为
    5 主动行为
    6 仪式行为
    7 生活行为
    8 随机行为

「用户正在和 Amo 聊天」绝对不会被「现在是晚安时间」抢走。
"""

from __future__ import annotations

TIER_REPLY = 1
TIER_CONTINUE = 2
TIER_CARE = 3
TIER_CURRENT = 4
TIER_PROACTIVE = 5
TIER_RITUAL = 6
TIER_LIFE = 7
TIER_RANDOM = 8

#: 每层的基础分。层与层之间差 0.08~0.10，够把上层的弱机会压在下层强机会前面。
TIER_BASE = {
    TIER_REPLY: 1.00,
    TIER_CONTINUE: 0.94,
    TIER_CARE: 0.86,
    TIER_CURRENT: 0.78,
    TIER_PROACTIVE: 0.68,
    TIER_RITUAL: 0.58,
    TIER_LIFE: 0.48,
    TIER_RANDOM: 0.38,
}

TIER_LABEL = {
    TIER_REPLY: "回答他",
    TIER_CONTINUE: "接着聊",
    TIER_CARE: "情绪/关系",
    TIER_CURRENT: "正在做的事",
    TIER_PROACTIVE: "主动",
    TIER_RITUAL: "仪式",
    TIER_LIFE: "生活",
    TIER_RANDOM: "随机",
}

#: BehaviorMemory 管的冷却（秒）：这些行为「做成没做成」它能看见（record_action）。
COOLDOWNS = {
    "reply": 0,
    "continue": 0,
    "care": 600,
    "proactive": 3600,
    "ritual:morning": 86400,
    "ritual:lunch": 86400,
    "ritual:goodnight": 86400,
    "ritual": 1800,
    "wander": 7200,
    "meal": 1800,
    "rest": 3600,
}

#: 这些冷却**不归** BehaviorMemory：额度/间隔和执行侧自己的账本绑在一起
#: （照片额度、说说每日条数）。两边都判会互相打架，所以只留一个地方。
EXTERNAL_COOLDOWNS = {
    "photo": "_image_share_quota + scene_photo_min_gap_minutes",
    "social": "social_scheduler 自己的每日额度",
}

#: 同一种动作在这么短时间内重复，算「复读」
REPEAT_WINDOW = 1800.0

_LIFE_KINDS = ("meal", "eat", "rest", "drink", "water", "sleep")


def tier_of(kind) -> int:
    kind = str(kind or "")
    if kind in ("reply", "answer"):
        return TIER_REPLY
    if kind == "continue":
        return TIER_CONTINUE
    # 场景引擎里的 "chat" 是「主动开个话头」，不是「接着他刚才的话」
    if kind == "chat":
        return TIER_PROACTIVE
    if kind in ("care", "comfort", "soothe", "report"):
        return TIER_CARE
    if kind == "current":
        return TIER_CURRENT
    if kind.startswith("proactive"):
        return TIER_PROACTIVE
    if kind.startswith("ritual"):
        return TIER_RITUAL
    if kind in _LIFE_KINDS:
        return TIER_LIFE
    return TIER_RANDOM


def cooldown_of(kind) -> float:
    kind = str(kind or "")
    if kind in COOLDOWNS:
        return float(COOLDOWNS[kind])
    prefix = kind.split(":", 1)[0]
    return float(COOLDOWNS.get(prefix, 0.0))


def label_of(kind) -> str:
    kind = str(kind or "")
    return TIER_LABEL.get(tier_of(kind), "随机")


__all__ = ["TIER_REPLY", "TIER_CONTINUE", "TIER_CARE", "TIER_CURRENT",
           "TIER_PROACTIVE", "TIER_RITUAL", "TIER_LIFE", "TIER_RANDOM",
           "TIER_BASE", "TIER_LABEL", "COOLDOWNS", "REPEAT_WINDOW",
           "tier_of", "cooldown_of", "label_of"]
