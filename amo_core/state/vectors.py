# -*- coding: utf-8 -*-
"""Amo 双雷达向量的单一维度定义。

soul 是相对稳定的人格/社会约束基线；state 是随事件变化的当下状态。
所有值统一为 0..1，避免不同子系统用 0..100 或 -100..100 混算。
"""

from __future__ import annotations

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
    """局部更新不清空其他维度；未知键不进入规范向量。"""
    merged = dict(current) if isinstance(current, dict) else dict(defaults)
    if isinstance(patch, dict):
        merged.update({key: value for key, value in patch.items() if key in defaults})
    return normalize_vector(merged, defaults)


def state_from_heartflow(values):
    """将 Heartflow 的 0..100 生理/情绪/欲望快照映射为规范状态向量。

    libido 与 reproduction 必须由 Heartflow 明确提供；不从亲密需求臆测性欲或繁衍欲。
    """
    source = values if isinstance(values, dict) else {}
    required = (
        "joy", "anger", "sadness", "fear", "energy", "desire_body",
        "desire_libido", "desire_reproduction",
    )
    if any(key not in source for key in required):
        return {}
    try:
        energy = float(source["energy"])
        raw = {
            "joy": float(source["joy"]) / 100.0,
            "anger": float(source["anger"]) / 100.0,
            "sadness": float(source["sadness"]) / 100.0,
            "fear": float(source["fear"]) / 100.0,
            "energy": energy / 100.0,
            "fatigue": 1.0 - energy / 100.0,
            "intimacy": float(source["desire_body"]) / 100.0,
            "libido": float(source["desire_libido"]) / 100.0,
            "reproduction": float(source["desire_reproduction"]) / 100.0,
        }
    except (TypeError, ValueError):
        return {}
    return normalize_vector(raw, STATE_DEFAULTS)


def radar_items(values, dimensions):
    vector = normalize_vector(values, dict((key, 0.5) for key, _ in dimensions))
    return [
        {"key": key, "label": label, "value": vector[key]}
        for key, label in dimensions
    ]


__all__ = [
    "SOUL_DIMENSIONS", "STATE_DIMENSIONS", "SOUL_DEFAULTS", "STATE_DEFAULTS",
    "normalize_vector", "merge_vector", "state_from_heartflow", "radar_items",
]
