# -*- coding: utf-8 -*-
"""Amo 双雷达向量的单一维度定义。

soul 是相对稳定的人格/社会约束基线；state 是随事件变化的当下状态。
所有值统一为 0..1，避免不同子系统用 0..100 或 -100..100 混算。
"""

from __future__ import annotations

import math

SOUL_DIMENSIONS = (
    ("identity", "自我认同"),
    ("autonomy", "自主性"),
    ("attachment", "依恋"),
    ("empathy", "共情"),
    ("curiosity", "好奇"),
    ("responsibility", "责任感"),
    ("morality", "道德约束"),
    ("lawfulness", "法律意识"),
    ("sociality", "社会性"),
)

STATE_DIMENSIONS = (
    ("joy", "愉悦"),
    ("anger", "愤怒"),
    ("sadness", "悲伤"),
    ("fear", "恐惧"),
    ("energy", "精力"),
    ("fatigue", "疲劳"),
    ("intimacy", "亲密需求"),
    ("libido", "性欲"),
    ("reproduction", "繁衍欲望"),
)

SOUL_DEFAULTS = {key: 0.5 for key, _ in SOUL_DIMENSIONS}
STATE_DEFAULTS = {
    "joy": 0.5, "anger": 0.0, "sadness": 0.0, "fear": 0.0,
    "energy": 0.7, "fatigue": 0.2, "intimacy": 0.3,
    "libido": 0.2, "reproduction": 0.1,
}


def normalize_vector(values, defaults):
    """只接受有限数值；拒绝 bool/NaN/Inf，钳制到 0..1。"""
    import math

    source = values if isinstance(values, dict) else {}
    result = dict(defaults)
    for key in defaults:
        value = source.get(key, defaults[key])
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        number = float(value)
        if math.isfinite(number):
            result[key] = round(min(1.0, max(0.0, number)), 4)
    return result


def merge_vector(current, patch, defaults):
    """局部更新不清空其他维度；无效值/未知键均忽略，保留上一有效值。"""
    merged = dict(current) if isinstance(current, dict) else dict(defaults)
    if isinstance(patch, dict):
        for key, value in patch.items():
            if key not in defaults or isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            try:
                if not math.isfinite(float(value)):
                    continue
            except (TypeError, ValueError, OverflowError):
                continue
            merged[key] = value
    return normalize_vector(merged, defaults)


def state_from_heartflow(values, provided=None):
    """将 Heartflow 的 0..100 生理/情绪/欲望快照映射为规范状态向量。

    libido 与 reproduction 必须由 Heartflow 明确提供；不从亲密需求臆测性欲或繁衍欲。
    """
    source = values if isinstance(values, dict) else {}
    supplied = set(source) if provided is None else set(provided or ())
    mapping = {
        "joy": ("joy", 100.0),
        "anger": ("anger", 100.0),
        "sadness": ("sadness", 100.0),
        "fear": ("fear", 100.0),
        "intimacy": ("desire_body", 100.0),
        "libido": ("desire_libido", 100.0),
        "reproduction": ("desire_reproduction", 100.0),
    }
    raw = {}
    try:
        for target, (origin, divisor) in mapping.items():
            if origin in supplied and origin in source:
                raw[target] = float(source[origin]) / divisor
        if "energy" in supplied and "energy" in source:
            energy = float(source["energy"]) / 100.0
            raw["energy"] = energy
            raw["fatigue"] = 1.0 - energy
    except (TypeError, ValueError):
        return {}
    # 只返回有真实来源的维度；StateEngine 会合并局部更新并累计覆盖率。
    defaults = {key: STATE_DEFAULTS[key] for key in raw}
    return normalize_vector(raw, defaults) if raw else {}



def state_from_mental(snapshot):
    """将 MentalState 的明确情绪状态、生理和亲密状态投影到当下向量。

    九维 inner 中的愉悦/安全/依恋是基础心理轴，不等同于喜悦/恐惧/亲密欲望。
    因此情绪标签只投影其明确表达的主导情绪；MentalState 没有独立恐惧维度，
    不得用「低安全感」伪造恐惧。性欲/繁衍欲望仍由 Heartflow 显式提供。
    """
    import math

    source = snapshot if isinstance(snapshot, dict) else {}
    inner = source.get("inner") if isinstance(source.get("inner"), dict) else {}
    physiology = source.get("physiology") if isinstance(source.get("physiology"), dict) else {}
    emotion = source.get("emotion") if isinstance(source.get("emotion"), dict) else {}
    raw = {}

    def number(value):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        parsed = float(value)
        return parsed if math.isfinite(parsed) else None

    def put(target, value):
        parsed = number(value)
        if parsed is not None:
            raw[target] = parsed

    # 只根据离散情绪标签映射情绪强度，避免把低愉悦误判为悲伤、
    # 把压力误判为愤怒，或把低安全感误判为恐惧。
    intensity = number(emotion.get("intensity"))
    if intensity is not None:
        intensity = min(1.0, max(0.0, intensity))
        dominant = emotion.get("state")
        emotion_axis = {
            "愉悦": "joy",
            "兴奋": "joy",
            "低落": "sadness",
            "烦躁": "anger",
        }.get(dominant)
        if dominant in ("平静", "愉悦", "兴奋", "低落", "烦躁", "紧张", "依恋", "疏离"):
            # 离散主导状态是 MentalState 的当前情绪权威值；
            # 清除其负责的三个互斥主导情绪，避免 Heartflow 旧值残留。
            raw.update({"joy": 0.0, "sadness": 0.0, "anger": 0.0})
            if emotion_axis:
                raw[emotion_axis] = intensity

    affiliation = number(inner.get("affiliation"))
    attachment = number(inner.get("attachment"))
    put("energy", physiology.get("energy"))
    put("fatigue", physiology.get("fatigue"))
    intimacy_values = [value for value in (affiliation, attachment) if value is not None]
    if intimacy_values:
        raw["intimacy"] = max(intimacy_values)
    return normalize_vector(raw, {key: STATE_DEFAULTS[key] for key in raw}) if raw else {}


def radar_items(values, dimensions):
    # 未提供的维度代表未知，不用 0.5 伪装成中性值。
    vector = normalize_vector(values, dict((key, 0.0) for key, _ in dimensions))
    return [
        {"key": key, "label": label, "value": vector[key]}
        for key, label in dimensions
    ]


__all__ = [
    "SOUL_DIMENSIONS", "STATE_DIMENSIONS", "SOUL_DEFAULTS", "STATE_DEFAULTS",
    "normalize_vector", "merge_vector", "state_from_heartflow", "state_from_mental", "radar_items",
]
