# -*- coding: utf-8 -*-
"""Interpret Heartflow 2.0 snapshots for concise, context-aware reply guidance.

The interpreter derives labels from the canonical axes/emotion traces/needs. It
never creates or persists a second emotion state.
"""
from __future__ import annotations

from typing import Any


class EmotionInterpreter:
    @staticmethod
    def interpret(
        feel: dict[str, Any] | None,
        recent_event: str = "",
        recent_note: str = "",
        relation: str = "",
        physiology: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        feel = feel or {}
        physiology = physiology or {}
        axes = feel.get("axes") or {}
        traces = feel.get("emotions") or {}
        needs = feel.get("needs") or {}
        body = feel.get("body") or {}

        ranked = sorted(
            ((key, item) for key, item in traces.items() if isinstance(item, dict)),
            key=lambda pair: float(pair[1].get("intensity", 0) or 0),
            reverse=True,
        )
        active = [
            {"key": key, "label": str(item.get("label") or key),
             "intensity": round(float(item.get("intensity", 0) or 0), 1),
             "cause": str(item.get("cause") or "")}
            for key, item in ranked if float(item.get("intensity", 0) or 0) >= 6
        ][:4]
        primary = active[0]["label"] if active else "平稳"
        secondary = [item["label"] for item in active[1:3]]
        need_labels = {
            "companionship": "陪伴", "reassurance": "安慰与确定感",
            "understanding": "理解", "closeness": "亲近",
            "autonomy": "自主空间", "rest": "休息",
            "expression": "表达", "resolution": "解决问题", "comfort": "舒适感", "comfort": "舒适感",
        }
        top_needs = sorted(needs.items(), key=lambda pair: float(pair[1] or 0), reverse=True)
        wants = [need_labels.get(k, k) for k, v in top_needs if float(v or 0) >= 18][:2]
        cause = recent_note or next((item["cause"] for item in active if item["cause"]), "")
        if not cause:
            cause = str((feel.get("last_event") or {}).get("cause") or "日常状态变化")

        valence = float(axes.get("valence", 8) or 0)
        arousal = float(axes.get("arousal", 32) or 0)
        agency = float(axes.get("agency", 12) or 0)
        affinity = float(axes.get("affinity", 62) or 0)
        fatigue = float(physiology.get("fatigue", 100 - float(body.get("energy", 65) or 0)))
        return {
            "primary": primary,
            "secondary": secondary,
            "emotions": active,
            "needs": wants,
            "cause": cause,
            "axes": {
                "valence": round(valence, 1), "arousal": round(arousal, 1),
                "agency": round(agency, 1), "affinity": round(affinity, 1),
            },
            "intensity": round(min(1.0, max(0.0, (active[0]["intensity"] / 100) if active else abs(valence) / 100)), 2),
            "fatigue": round(fatigue, 1),
            "relation": relation,
            "recent_event": recent_event,
        }

    @staticmethod
    def prompt_summary(state: dict[str, Any] | None) -> str:
        state = state or {}
        primary = str(state.get("primary") or "平稳")
        secondary = "、".join(state.get("secondary") or [])
        emotions = state.get("emotions") or []
        cause = str(state.get("cause") or "")
        needs = "、".join(state.get("needs") or [])
        axes = state.get("axes") or {}
        valence = float(axes.get("valence", 0) or 0)
        arousal = float(axes.get("arousal", 0) or 0)

        parts = ["当前情绪以%s为主" % primary]
        if secondary:
            parts.append("同时有%s" % secondary)
        if cause and cause != "日常状态变化":
            parts.append("这与%s有关" % cause)
        if needs:
            parts.append("内在更需要%s" % needs)
        if valence <= -25:
            parts.append("整体感受偏负面")
        elif valence >= 25:
            parts.append("整体感受偏积极")
        if arousal >= 70:
            parts.append("情绪唤醒较高")
        return "；".join(parts) + "。"
