# -*- coding: utf-8 -*-
"""给面板 / 日志 / 提示词的只读快照（不含原始长文本）。"""

from __future__ import annotations

import time

from . import transition
from .vectors import SOUL_DIMENSIONS, STATE_DIMENSIONS, radar_items
from .domains import activity as activity_domain
from .domains import conversation as conversation_domain


def _safe_float(value, default=0.0):
    try:
        result = float(value)
        return result if result == result and abs(result) != float("inf") else default
    except (TypeError, ValueError):
        return default


def _mental_state_summary(data: dict) -> dict:
    """只暴露当前状态摘要，不把旧库里的原始附加字段透传到 WebAPI。"""
    if not isinstance(data, dict) or not data:
        return {}
    emotion = data.get("emotion") if isinstance(data.get("emotion"), dict) else {}
    inner = data.get("inner") if isinstance(data.get("inner"), dict) else {}
    physiology = data.get("physiology") if isinstance(data.get("physiology"), dict) else {}
    return {
        "state": str(emotion.get("state") or ""),
        "intensity": round(_safe_float(emotion.get("intensity")), 3),
        "trend": int(_safe_float(emotion.get("trend"))),
        "inner": dict(inner),
        "physiology": {
            key: round(_safe_float(physiology[key]), 3)
            for key in ("energy", "fatigue", "hunger", "sleepiness", "pain")
            if isinstance(physiology.get(key), (int, float))
        },
        "schema_version": int(_safe_float(data.get("schema_version") or data.get("version"))),
    }


def snapshot(state, *, umo="", now=None, bus=None) -> dict:
    now = float(now or time.time())
    conv = state.conversation
    target = str(umo or conv.get("last_umo") or "")
    info = conversation_domain.live(conv, target, now) if target else {
        "status": transition.IDLE, "age": 1e9, "live": False, "umo": "",
    }
    busy = conversation_domain.busy(conv, now)
    return {
        "updated_at": round(float(state.get("updated_at") or 0.0), 3),
        "world": dict(state.world),
        "activity": {
            "expected": (state.activity.get("expected") or {}).get("label", ""),
            "expected_confidence": round(float(
                (state.activity.get("expected") or {}).get("confidence") or 0.0), 3),
            "planned": (state.activity.get("planned") or {}).get("activity", ""),
            "actual": activity_domain.actual_label(state.activity),
            "divergence": state.activity.get("divergence") or {},
            "source": state.activity.get("source") or "",
            "confidence": round(float(state.activity.get("confidence") or 0.0), 3),
        },
        "conversation": {
            "umo": target,
            "status": info.get("status"),
            "label": transition.label(info.get("status") or ""),
            "age": int(max(0, min(1e9, float(info.get("age") or 0)))) if info.get("age", 1e9) < 1e8 else -1,
            "busy": bool(busy.get("live")),
            "busy_umo": busy.get("umo") or "",
            "turns": int((conversation_domain.room(conv, target).get("user_turns") or 0)) if target else 0,
        },
        "schedule": {
            "day_count": len(state.schedule.get("days") or {}),
            "updated_at": round(float(state.schedule.get("updated_at") or 0.0), 3),
            "legacy_imported": bool((state.get("schedule_meta") or {}).get("legacy_imported")),
        },
        "emotion": {
            "mood": state.emotion.get("mood") or "",
            "inner": dict(state.emotion.get("inner") or {}),
            "mental_state": _mental_state_summary(state.emotion.get("mental_state") or {}),
            "mental_state_source": state.emotion.get("mental_state_source") or "",
            "mental_state_at": round(float(state.emotion.get("mental_state_at") or 0.0), 3),
        },
        "soul": {
            "values": {
                key: value for key, value in (state.get("soul") or {}).items()
                if key in set((state.get("soul_meta") or {}).get("verified") or ())
            },
            "initialized": bool((state.get("soul_meta") or {}).get("initialized")),
            "has_data": bool((state.get("soul_meta") or {}).get("has_data")
                             or (state.get("soul_meta") or {}).get("verified")),
            "complete": bool((state.get("soul_meta") or {}).get("complete")
                             or (state.get("soul_meta") or {}).get("initialized")),
            "coverage": len((state.get("soul_meta") or {}).get("verified") or ()),
            "dimension_count": len(SOUL_DIMENSIONS),
            "provided": list((state.get("soul_meta") or {}).get("provided") or ()),
            "verified": list((state.get("soul_meta") or {}).get("verified") or ()),
            "provenance": dict((state.get("soul_meta") or {}).get("provenance") or {}),
            "radar": radar_items({
                key: value for key, value in (state.get("soul") or {}).items()
                if key in set((state.get("soul_meta") or {}).get("verified") or ())
            }, SOUL_DIMENSIONS),
        },
        "state_vector": {
            "values": {
                key: value for key, value in (state.get("state_vector") or {}).items()
                if key in set((state.get("state_meta") or {}).get("provided") or ())
            },
            "initialized": bool((state.get("state_meta") or {}).get("initialized")),
            "has_data": bool((state.get("state_meta") or {}).get("has_data")
                             or (state.get("state_meta") or {}).get("provided")),
            "complete": bool((state.get("state_meta") or {}).get("complete")
                             or (state.get("state_meta") or {}).get("initialized")),
            "coverage": len((state.get("state_meta") or {}).get("provided") or ()),
            "dimension_count": len(STATE_DIMENSIONS),
            "provenance": dict((state.get("state_meta") or {}).get("provenance") or {}),
            "radar": radar_items({
                key: value for key, value in (state.get("state_vector") or {}).items()
                if key in set((state.get("state_meta") or {}).get("provided") or ())
            }, STATE_DIMENSIONS),
        },
        "relation": dict(state.relation),
        "social": {
            "pending": len((state.social.get("pending") or {})),
            "last_contact": round(float(state.social.get("last_contact") or 0.0), 3),
        },
        "behavior": {
            "current": state.behavior.get("current") or "",
            "last": state.behavior.get("last") or "",
            "since": round(float(state.behavior.get("since") or 0.0), 3),
            "opportunities": list(state.behavior.get("opportunities") or [])[:8],
        },
        "events": bus.snapshot(8) if bus is not None else [],
    }


def prompt_line(state, umo="", now=None) -> str:
    """提示词里最多加一句「对话进行中」；没在聊就不占 token。"""
    conv = state.conversation
    target = str(umo or conv.get("last_umo") or "")
    if not target:
        return ""
    line = conversation_domain.line(conv, target, float(now or time.time()))
    return ("对话：%s。" % line) if line else ""


__all__ = ["snapshot", "prompt_line"]
