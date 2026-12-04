# -*- coding: utf-8 -*-
"""日程例行时间策略：稳定约束 + 可复现的每日轻微变化。"""

from __future__ import annotations

import copy
import math
import random
from datetime import date


DEFAULT_ROUTINE = {
    "adaptive_timing": True,
    "day_shift_range_min": [-20, 30],
    "social_probability": 0.28,
    "social_days": [],
}


def normalize_routine(value):
    source = value if isinstance(value, dict) else {}
    routine = dict(source)
    adaptive = source.get("adaptive_timing", True)
    if isinstance(adaptive, str):
        adaptive = adaptive.strip().lower() not in ("0", "false", "off", "no", "disabled")
    routine["adaptive_timing"] = bool(adaptive)
    raw_range = source.get("day_shift_range_min", DEFAULT_ROUTINE["day_shift_range_min"])
    if not isinstance(raw_range, (list, tuple)) or len(raw_range) != 2:
        raw_range = DEFAULT_ROUTINE["day_shift_range_min"]
    try:
        low, high = int(raw_range[0]), int(raw_range[1])
    except (TypeError, ValueError):
        low, high = DEFAULT_ROUTINE["day_shift_range_min"]
    low = max(-90, min(90, low))
    high = max(-90, min(90, high))
    if low > high:
        low, high = high, low
    routine["day_shift_range_min"] = [low, high]
    try:
        probability = float(source.get("social_probability", DEFAULT_ROUTINE["social_probability"]))
        if not math.isfinite(probability):
            raise ValueError("non-finite social probability")
    except (TypeError, ValueError):
        probability = DEFAULT_ROUTINE["social_probability"]
    routine["social_probability"] = max(0.0, min(1.0, probability))
    days = source.get("social_days", [])
    routine["social_days"] = sorted({
        int(day) for day in days
        if str(day).lstrip("-").isdigit() and 0 <= int(day) <= 6
    }) if isinstance(days, (list, tuple, set)) else []
    return routine


def _rng(ctx, salt):
    seed = (ctx or {}).get("seed")
    day = (ctx or {}).get("day")
    return random.Random("%s|%s|%s" % (seed, day, salt))


def _minutes(value):
    try:
        hour, minute = str(value).strip().split(":", 1)
        hour, minute = int(hour), int(minute)
        if hour == 24 and minute == 0:
            return 1440
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            return None
        return hour * 60 + minute
    except (TypeError, ValueError):
        return None


def _clock(value):
    value = max(0, min(1440, int(value)))
    if value == 1440:
        return "24:00"
    return "%02d:%02d" % (value // 60, value % 60)


def apply_routine_timing(segments, ctx):
    """按日期稳定抽取轻微作息偏移；同一天重复生成结果不抖动。"""
    profile = (ctx or {}).get("profile") or {}
    routine = normalize_routine(profile.get("routine") if isinstance(profile, dict) else {})
    if not routine["adaptive_timing"] or not isinstance(segments, list):
        return segments
    low, high = routine["day_shift_range_min"]
    shift = _rng(ctx, "routine-timing").randint(low, high)
    if shift == 0:
        return segments
    out = copy.deepcopy(segments)
    for item in out:
        if not isinstance(item, dict):
            continue
        start = _minutes(item.get("start"))
        end = _minutes(item.get("end"))
        shifted_start = start if start in (None, 0) else max(0, min(1440, start + shift))
        shifted_end = end if end in (None, 1440) else max(0, min(1440, end + shift))
        if start is not None and end is not None and shifted_end <= shifted_start:
            continue
        if start is not None and start != 0:
            item["start"] = _clock(shifted_start)
        if end is not None and end != 1440:
            item["end"] = _clock(shifted_end)
    return out


def social_evening_today(ctx):
    """社交晚间按角色策略和日期种子决定，不再固定周二/周四。"""
    profile = (ctx or {}).get("profile") or {}
    routine = normalize_routine(profile.get("routine") if isinstance(profile, dict) else {})
    if routine["social_days"]:
        day = (ctx or {}).get("day")
        try:
            weekday = day.weekday() if hasattr(day, "weekday") else date.fromisoformat(str(day)[:10]).weekday()
            return weekday in routine["social_days"]
        except (TypeError, ValueError):
            pass
    return _rng(ctx, "social-evening").random() < routine["social_probability"]


__all__ = [
    "DEFAULT_ROUTINE", "normalize_routine", "apply_routine_timing",
    "social_evening_today",
]
