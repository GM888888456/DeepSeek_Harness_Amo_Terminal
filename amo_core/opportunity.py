# -*- coding: utf-8 -*-
"""机会引擎（Opportunity Engine）2026-12-04。

用户口径：日程只说明「她现在身处怎样的生活环境」，不规定「几点做什么」。
什么时候突然想拍照、想找他说话、想发条说说，由这个引擎按场景概率随机产生
**机会**，再由判定器看当下的状态决定要不要真的做——随机的是机会，不是执行。

    World State（当前日程 / 场景）
        ↓
    Opportunity Engine      掷「下一次机会在什么时候」「是什么机会」
        ↓
    judge(...)              最近刚拍过？刚主动过？在睡觉？额度用完？→ 放弃
        ↓
    执行（photo / chat / social）

几条设计口径：

- 间隔不是 ``randint(1, 60)`` 那种均匀分布，用指数分布（自然聚集）+ 上下限；
  不同场景的平均间隔不同：开会很久才想一次，吃饭/逛街想得勤。
- 机会类型按场景加权：开会几乎只有「安静」，咖啡店拍照/聊天都高。
- 判定全在确定性代码里，模型不参与「要不要」这一步；它只在执行时决定说什么。
- 纯函数、可注入 roll，宿主和容器都能跑测试。
"""

from __future__ import annotations

import math

KIND_CHAT = "chat"
KIND_PHOTO = "photo"
KIND_SOCIAL = "social"
KIND_QUIET = "quiet"
KINDS = (KIND_PHOTO, KIND_CHAT, KIND_SOCIAL, KIND_QUIET)

#: 场景（category）→ 机会权重
BASE_WEIGHTS = {
    "work":     {KIND_CHAT: 0.10, KIND_PHOTO: 0.02, KIND_SOCIAL: 0.02, KIND_QUIET: 0.86},
    "commute":  {KIND_CHAT: 0.08, KIND_PHOTO: 0.00, KIND_SOCIAL: 0.00, KIND_QUIET: 0.92},
    "meal":     {KIND_CHAT: 0.30, KIND_PHOTO: 0.28, KIND_SOCIAL: 0.17, KIND_QUIET: 0.25},
    "rest":     {KIND_CHAT: 0.32, KIND_PHOTO: 0.24, KIND_SOCIAL: 0.14, KIND_QUIET: 0.30},
    "life":     {KIND_CHAT: 0.30, KIND_PHOTO: 0.26, KIND_SOCIAL: 0.16, KIND_QUIET: 0.28},
    "play":     {KIND_CHAT: 0.28, KIND_PHOTO: 0.30, KIND_SOCIAL: 0.20, KIND_QUIET: 0.22},
    "social":   {KIND_CHAT: 0.30, KIND_PHOTO: 0.24, KIND_SOCIAL: 0.22, KIND_QUIET: 0.24},
    "exercise": {KIND_CHAT: 0.12, KIND_PHOTO: 0.18, KIND_SOCIAL: 0.10, KIND_QUIET: 0.60},
    "sleep":    {KIND_CHAT: 0.00, KIND_PHOTO: 0.00, KIND_SOCIAL: 0.00, KIND_QUIET: 1.00},
    "other":    {KIND_CHAT: 0.22, KIND_PHOTO: 0.18, KIND_SOCIAL: 0.10, KIND_QUIET: 0.50},
}

#: 场景类型（zone）优先于 category：咖啡店/景区/家里/办公室各有各的节奏
ZONE_WEIGHTS = {
    "cafe":    {KIND_CHAT: 0.32, KIND_PHOTO: 0.34, KIND_SOCIAL: 0.18, KIND_QUIET: 0.16},
    "scenic":  {KIND_CHAT: 0.18, KIND_PHOTO: 0.40, KIND_SOCIAL: 0.22, KIND_QUIET: 0.20},
    "home":    {KIND_CHAT: 0.34, KIND_PHOTO: 0.24, KIND_SOCIAL: 0.14, KIND_QUIET: 0.28},
    "bedroom": {KIND_CHAT: 0.20, KIND_PHOTO: 0.10, KIND_SOCIAL: 0.02, KIND_QUIET: 0.68},
    "office":  {KIND_CHAT: 0.10, KIND_PHOTO: 0.02, KIND_SOCIAL: 0.02, KIND_QUIET: 0.86},
}

#: 平均多久想一次事（分钟）；越闲越密
MEAN_FACTOR = {
    "work": 1.8, "commute": 2.0, "meal": 0.8, "rest": 0.9, "life": 1.0,
    "play": 0.8, "social": 0.9, "exercise": 1.4, "sleep": 4.0, "other": 1.2,
}

#: 硬边界（秒）
PHOTO_GAP = 90 * 60
CHAT_GAP = 60 * 60
SOCIAL_GAP = 6 * 60 * 60


def _category(activity) -> str:
    return str((activity or {}).get("category") or "").strip().lower()


def weights_for(activity) -> dict:
    """这一格的机会权重（zone 优先，其次 category）。"""
    zone = str((activity or {}).get("zone") or "").strip().lower()
    if zone in ZONE_WEIGHTS:
        return dict(ZONE_WEIGHTS[zone])
    category = _category(activity)
    return dict(BASE_WEIGHTS.get(category) or BASE_WEIGHTS["other"])


def mean_minutes(activity, base=45.0) -> float:
    """这一格「平均多久产生一次机会」：开会拖着，吃饭逛街勤快。"""
    try:
        factor = float(MEAN_FACTOR.get(_category(activity), 1.2))
    except Exception:
        factor = 1.2
    return max(5.0, float(base or 45.0) * factor)


def pick_kind(activity, roll: float) -> str:
    """按权重掷一个机会类型；roll 在 [0,1)。"""
    weights = weights_for(activity)
    total = sum(max(0.0, float(weights.get(kind, 0.0))) for kind in KINDS) or 1.0
    try:
        target = max(0.0, min(1.0, float(roll))) * total
    except (TypeError, ValueError):
        target = 0.5 * total
    acc = 0.0
    for kind in KINDS:
        acc += max(0.0, float(weights.get(kind, 0.0)))
        if target <= acc:
            return kind
    return KIND_QUIET


def gap_seconds(roll: float, *, mean=45.0, min_minutes=8.0, max_minutes=120.0,
                remaining_minutes=None):
    """下一次机会隔多久：指数分布（自然聚集）+ 上下限；这一格放不下就返回 None。"""
    try:
        r = float(roll)
    except (TypeError, ValueError):
        r = 0.5
    r = min(0.999, max(0.0, r))
    try:
        gap = -max(1.0, float(mean)) * math.log(1.0 - r)
    except (ValueError, OverflowError):
        gap = float(mean)
    gap = max(float(min_minutes or 0), min(float(max_minutes or 1e9), gap))
    if remaining_minutes is not None and gap > max(0.0, float(remaining_minutes) - 5):
        return None
    return gap * 60.0


def judge(kind, *, roll=0.5, since_photo=None, since_chat=None, since_social=None,
          daily_photo=0, daily_chat=0, daily_social=0,
          max_photo=10, max_chat=3, max_social=1,
          since_his_msg=None, quiet=False, sleeping=False, energy=0.6,
          photo_prob=0.28, threshold=0.5) -> dict:
    """机会产生之后：结合当下状态判「值不值得做」。返回 ``{act, score, why}``。

    参数全部由调用方给（都是现成的数字/布尔），这里不读时钟、不读配置。
    """
    if kind == KIND_QUIET:
        return {"act": False, "score": 0.0, "why": "安静待着"}
    if sleeping:
        return {"act": False, "score": 0.0, "why": "她在睡觉"}
    if quiet:
        return {"act": False, "score": 0.0, "why": "静音时段"}
    try:
        energy = max(0.0, min(1.0, float(energy)))
    except (TypeError, ValueError):
        energy = 0.6

    if kind == KIND_PHOTO:
        if since_photo is not None and float(since_photo) < PHOTO_GAP:
            return {"act": False, "score": 0.0, "why": "刚发过照片"}
        if int(daily_photo or 0) >= int(max_photo or 0):
            return {"act": False, "score": 0.0, "why": "今天照片额度用完"}
        if since_his_msg is not None and float(since_his_msg) < 120:
            return {"act": False, "score": 0.0, "why": "他刚说完，先接话"}
        score = 0.55 + 0.30 * (energy - 0.5)
        act = score >= threshold and float(roll) < float(photo_prob)
        return {"act": act, "score": round(score, 3),
                "why": "想拍一张" if act else "这轮没拍"}

    if kind == KIND_CHAT:
        if since_chat is not None and float(since_chat) < CHAT_GAP:
            return {"act": False, "score": 0.0, "why": "刚主动找过他"}
        if int(daily_chat or 0) >= int(max_chat or 0):
            return {"act": False, "score": 0.0, "why": "今天主动次数够了"}
        if since_his_msg is not None and float(since_his_msg) < 120:
            return {"act": False, "score": 0.0, "why": "他正在说话，不用另起话头"}
        score = 0.55 + 0.35 * (energy - 0.5)
        if since_his_msg is not None and float(since_his_msg) < 3600:
            score += 0.15
        act = score >= threshold and float(roll) < min(0.9, score)
        return {"act": act, "score": round(score, 3),
                "why": "想跟他说句话" if act else "这轮没开口"}

    if kind == KIND_SOCIAL:
        if since_social is not None and float(since_social) < SOCIAL_GAP:
            return {"act": False, "score": 0.0, "why": "刚发过说说"}
        if int(daily_social or 0) >= int(max_social or 0):
            return {"act": False, "score": 0.0, "why": "今天说说到顶了"}
        score = 0.50 + 0.25 * (energy - 0.5)
        act = score >= threshold and float(roll) < min(0.8, score)
        return {"act": act, "score": round(score, 3),
                "why": "想发条说说" if act else "这轮没发"}

    return {"act": False, "score": 0.0, "why": "没有这种机会"}


__all__ = [
    "KIND_CHAT", "KIND_PHOTO", "KIND_SOCIAL", "KIND_QUIET", "KINDS",
    "BASE_WEIGHTS", "ZONE_WEIGHTS", "MEAN_FACTOR",
    "PHOTO_GAP", "CHAT_GAP", "SOCIAL_GAP",
    "weights_for", "mean_minutes", "pick_kind", "gap_seconds", "judge",
]
