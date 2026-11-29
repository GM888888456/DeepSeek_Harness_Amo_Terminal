# -*- coding: utf-8 -*-
"""Heartflow 2.0 — continuous affect, persistent emotion traces and needs.

The engine owns one canonical state. Legacy event names and bump keys are accepted
only as an input adapter; seven-emotion/six-desire dimensions are never persisted.
"""
from __future__ import annotations

import math
import time
from enum import Enum
from typing import Any


class _StrEnum(str, Enum):
    def __str__(self):
        return str(self.value)


class HeartflowEvent(_StrEnum):
    TIME_TICK = "time_tick"
    CHAT_REPLY = "chat_reply"
    CHAT_IGNORED = "chat_ignored"
    CHAT_PRAISE = "chat_praise"
    CHAT_INSULT = "chat_insult"
    CHAT_GREED = "chat_greed"
    CHAT_EGO = "chat_ego"
    CHAT_TEASE = "chat_tease"
    CHAT_FOOD = "chat_food"
    CHAT_AFFECTION = "chat_affection"
    MONEY_GIFT = "money_gift"
    MONEY_TIP = "money_tip"
    MONEY_TIGHT = "money_tight"
    PHOTO_SENT = "photo_sent"
    VOICE_SENT = "voice_sent"
    MEAL = "meal"
    MEDICAL_SICK = "medical_sick"
    MEDICAL_TREATED = "medical_treated"
    PERIOD_START = "period_start"
    PERIOD_END = "period_end"
    TRIP_START = "trip_start"
    TRIP_END = "trip_end"
    WISH_MOVE = "wish_move"
    MIRROR = "mirror"
    PHYSIOLOGY_STRESS = "physiology_stress"
    PHYSIOLOGY_FATIGUE = "physiology_fatigue"
    PHYSIOLOGY_HORMONAL_SHIFT = "physiology_shift"
    PHYSIOLOGY_RECOVERY = "physiology_recovery"
    WEATHER_BAD = "weather_bad"
    WEATHER_CLEAR = "weather_clear"
    WEATHER_BAD = "weather_bad"
    WEATHER_CLEAR = "weather_clear"


AXIS_DEFAULTS = {"valence": 8.0, "arousal": 32.0, "agency": 12.0, "affinity": 62.0}
NEED_DEFAULTS = {
    "companionship": 12.0, "reassurance": 8.0, "understanding": 10.0,
    "closeness": 14.0, "autonomy": 35.0, "rest": 12.0,
    "expression": 8.0, "resolution": 5.0, "comfort": 8.0, "comfort": 8.0,
}
BODY_DEFAULTS = {"hunger": 30.0, "energy": 65.0}
EMOTION_META = {
    "joy": ("开心", 0.0, 0.0, 1.5),
    "amusement": ("觉得有趣", 0.4, 0.6, 1.0),
    "anticipation": ("期待", 0.4, 0.5, 3.0),
    "contentment": ("满足", 0.0, 0.0, 3.0),
    "excitement": ("兴奋", 0.0, 1.0, 1.0),
    "calm": ("安心", 0.0, -0.5, 4.0),
    "sadness": ("难过", -1.0, -0.5, 5.0),
    "disappointment": ("失望", -0.8, 0.0, 7.0),
    "hurt": ("委屈", -0.8, 0.4, 8.0),
    "loneliness": ("孤独", -0.7, -0.2, 8.0),
    "anger": ("生气", -0.8, 0.9, 3.0),
    "irritation": ("烦躁", -0.5, 0.7, 2.0),
    "worry": ("担心", -0.5, 0.7, 5.0),
    "fear": ("害怕", -0.8, 1.0, 4.0),
    "longing": ("想念", -0.1, 0.4, 10.0),
    "jealousy": ("吃醋", -0.5, 0.8, 7.0),
    "affection": ("依恋", 0.6, 0.2, 18.0),
    "curiosity": ("好奇", 0.2, 0.7, 1.0),
    "confusion": ("困惑", -0.1, 0.5, 1.5),
    "surprise": ("惊讶", 0.1, 1.0, 0.5),
    "amusement": ("觉得好笑", 0.5, 0.6, 1.5),
    "anticipation": ("期待", 0.4, 0.6, 2.5),
    "fatigue": ("疲惫", -0.2, -0.6, 3.0),
    "relief": ("释然", 0.7, -0.3, 2.0),
}
EVENT_RULES = {
    "chat_reply": ({"joy": 1.8, "contentment": 1.2}, {"companionship": -1.5, "understanding": -0.5}, 1.5, 0.3, 0.0),
    "chat_ignored": ({"loneliness": 3.5, "disappointment": 2.0}, {"companionship": 4.0, "reassurance": 2.0}, -3.0, 1.0, -0.5),
    "chat_praise": ({"joy": 2.5, "affection": 1.2}, {"reassurance": -1.0}, 3.0, 0.5, 0.0),
    "chat_insult": ({"anger": 5.0, "hurt": 3.5}, {"resolution": 3.0, "understanding": 2.0}, -7.0, 3.0, -2.0),
    "chat_greed": ({"curiosity": 1.0, "excitement": 1.0}, {}, 1.0, 1.0, 0.0),
    "chat_ego": ({"amusement": 1.0, "irritation": 0.5}, {}, 0.5, 0.8, 0.0),
    "chat_tease": ({"affection": 2.0, "excitement": 1.5}, {"closeness": 3.0}, 2.0, 2.0, 1.0),
    "chat_food": ({"joy": 1.0, "anticipation": 1.0}, {}, 1.0, 0.8, 0.0),
    "chat_affection": ({"affection": 2.5, "calm": 1.5}, {"reassurance": -2.0, "closeness": 1.0}, 3.0, -0.5, 2.0),
    "money_gift": ({"joy": 2.0, "surprise": 1.5}, {}, 2.5, 0.8, 0.0),
    "money_tip": ({"joy": 1.5, "surprise": 1.0}, {}, 1.5, 0.8, 0.0),
    "money_tight": ({"worry": 3.0, "disappointment": 1.0}, {"reassurance": 1.5}, -2.0, 1.0, -1.0),
    "photo_sent": ({"joy": 1.5, "affection": 0.8}, {"companionship": -0.5}, 1.5, 0.5, 0.5),
    "voice_sent": ({"joy": 1.5, "calm": 1.0}, {"companionship": -1.0, "reassurance": -0.5}, 2.0, -0.3, 0.5),
    "meal": ({"contentment": 1.0}, {"rest": -0.5}, 1.0, -0.5, 0.0),
    "medical_sick": ({"fatigue": 3.0, "sadness": 1.5}, {"rest": 3.0}, -1.5, -1.0, 0.0),
    "medical_treated": ({"relief": 2.0, "calm": 1.0}, {"rest": -1.0}, 1.5, -0.5, 0.0),
    "period_start": ({"fatigue": 2.0, "irritation": 1.5}, {"rest": 2.0}, -1.0, -0.5, 0.0),
    "period_end": ({"relief": 1.5, "contentment": 0.8}, {"rest": -0.5}, 1.0, -0.3, 0.0),
    "trip_start": ({"joy": 3.0, "excitement": 2.0}, {"curiosity": 1.0}, 3.0, 2.0, 0.0),
    "trip_end": ({"fatigue": 1.5, "disappointment": 0.5}, {"rest": 1.5}, -0.5, -1.0, 0.0),
    "wish_move": ({"contentment": 1.0, "affection": 0.5}, {"understanding": -0.5}, 1.0, 0.0, 0.5),
    "mirror": ({"joy": 1.0, "contentment": 0.8}, {}, 1.0, 0.3, 0.0),
    "physiology_stress": ({"worry": 1.5, "irritation": 1.0}, {"rest": 1.0}, -0.8, 1.5, 0.0),
    "physiology_fatigue": ({"fatigue": 2.5}, {"rest": 2.0}, -0.8, -1.5, 0.0),
    "physiology_shift": ({"irritation": 0.8, "sadness": 0.5}, {}, -0.3, 0.5, 0.0),
    "physiology_recovery": ({"relief": 1.5, "calm": 1.0}, {"rest": -2.0}, 1.0, -1.0, 0.0),
    "weather_bad": ({"sadness": 1.0, "irritation": 0.4}, {}, -1.2, 0.3, 0.0),
    "weather_clear": ({"joy": 1.0, "calm": 0.5}, {}, 1.2, 0.2, 0.0),
    "weather_bad": ({"sadness": 0.8, "contentment": -0.4}, {}, -0.8, 0.2, 0.0),
    "weather_clear": ({"contentment": 0.8, "joy": 0.5}, {}, 0.8, 0.1, 0.0),
}
EVENT_NOTES = {
    "chat_reply": "刚刚有了一段正常交流", "chat_ignored": "联系暂时没有得到回应",
    "chat_praise": "收到了肯定和赞美", "chat_insult": "交流中出现了冒犯或冲突",
    "chat_tease": "出现了亲密互动", "chat_affection": "收到了明确的关心和 affection",
    "money_tight": "出现了财务压力", "trip_start": "开始一段出行或旅行",
    "trip_end": "旅行结束，身体可能需要恢复", "medical_sick": "身体状态出现不适",
    "medical_treated": "身体状况得到处理", "period_start": "生理周期进入经期",
    "period_end": "生理周期不适阶段结束",
    "weather_bad": "天气转为阴雨或恶劣天气", "weather_clear": "天气转晴",
    "weather_bad": "天气转为阴雨或恶劣天气", "weather_clear": "天气转晴",
}
LEGACY_EMOTION_MAP = {
    "joy": ("joy", 1.0, 0.0), "anger": ("anger", -0.7, 0.9),
    "sadness": ("sadness", -0.9, -0.4), "fear": ("fear", -0.8, 0.9),
    "love": ("affection", 0.5, 0.1), "disgust": ("irritation", -0.6, 0.6),
    "surprise": ("surprise", 0.1, 0.9),
}
LEGACY_NEED_MAP = {
    "desire_eye": "companionship", "desire_ear": "reassurance",
    "desire_nose": "comfort", "desire_tongue": "comfort",
    "desire_body": "closeness", "desire_mind": "understanding",
}


def _clamp(value: Any, low: float = 0.0, high: float = 100.0) -> float:
    try:
        return max(low, min(high, float(value)))
    except (TypeError, ValueError):
        return low


def _signed(value: Any) -> float:
    return _clamp(value, -100.0, 100.0)


class Heartflow:
    """Single source of truth for affect axes, emotion traces and needs."""

    KEY = "heartflow_v2"
    LEGACY_KEY = "heartflow"
    LOG_KEY = "heartflow_v2_log"

    def __init__(self, db):
        self.db = db
        self._state = self._load_state()

    def _default_state(self):
        return {
            "version": 2, "updated_at": time.time(),
            "axes": dict(AXIS_DEFAULTS), "emotions": {},
            "needs": dict(NEED_DEFAULTS), "body": dict(BODY_DEFAULTS),
            "baseline": dict(AXIS_DEFAULTS), "last_event": None,
        }

    def _load_state(self):
        try:
            raw = self.db.kv_get(self.KEY, {}) or {}
        except Exception:
            raw = {}
        if isinstance(raw, dict) and raw.get("version") == 2 and isinstance(raw.get("axes"), dict):
            state = self._default_state()
            state.update(raw)
            for key, default in AXIS_DEFAULTS.items():
                state["axes"][key] = _signed(state["axes"].get(key, default))
            if not isinstance(state.get("needs"), dict):
                state["needs"] = dict(NEED_DEFAULTS)
            if not isinstance(state.get("body"), dict):
                state["body"] = dict(BODY_DEFAULTS)
            if not isinstance(state.get("axes"), dict):
                state["axes"] = dict(AXIS_DEFAULTS)
            for key, default in NEED_DEFAULTS.items():
                state["needs"][key] = _clamp(state["needs"].get(key, default))
            for key, default in BODY_DEFAULTS.items():
                state["body"][key] = _clamp(state["body"].get(key, default))
            state["emotions"] = state.get("emotions") if isinstance(state.get("emotions"), dict) else {}
            return state
        state = self._default_state()
        # One-time, loss-minimising migration: legacy dimensions become axes/tags/needs.
        try:
            legacy = self.db.kv_get(self.LEGACY_KEY, {}) or {}
        except Exception:
            legacy = {}
        if isinstance(legacy, dict) and legacy:
            base = _clamp(legacy.get("base", 30.0))
            deviations = {}
            for key, (tag, valence, arousal) in LEGACY_EMOTION_MAP.items():
                amount = max(0.0, _clamp(legacy.get(key, base)) - base)
                if amount:
                    deviations[key] = amount
                    self._upsert_emotion(state, tag, min(65.0, amount * 0.75), "旧版情绪状态迁移", now=time.time())
                    state["axes"]["valence"] += valence * amount * 0.35
                    state["axes"]["arousal"] += arousal * amount * 0.25
            for old, need in LEGACY_NEED_MAP.items():
                if old in legacy:
                    state["needs"][need] = max(state["needs"].get(need, 0), _clamp(legacy[old] - base))
            state["body"]["hunger"] = _clamp(legacy.get("hunger", 30.0))
            state["body"]["energy"] = _clamp(legacy.get("energy", 65.0))
            state["axes"]["valence"] = _signed(state["axes"]["valence"])
            state["axes"]["arousal"] = _clamp(state["axes"]["arousal"])
        try:
            self.db.kv_set(self.KEY, state)
        except Exception:
            pass
        return state

    def _save_state(self, state=None):
        if state is not None:
            self._state = state
        self._state["updated_at"] = time.time()
        try:
            self.db.kv_set(self.KEY, self._state)
        except Exception:
            pass
        return self.snapshot()

    def snapshot(self):
        state = self._state
        emotions = {}
        for key, item in state.get("emotions", {}).items():
            if not isinstance(item, dict):
                continue
            intensity = _clamp(item.get("intensity", 0))
            if intensity >= 1:
                emotions[key] = dict(item, intensity=round(intensity, 1))
        ranked = sorted(emotions.items(), key=lambda pair: pair[1]["intensity"], reverse=True)
        primary = ranked[0][0] if ranked else "neutral"
        secondary = [key for key, _ in ranked[1:4]]
        baseline = dict(state.get("baseline") or AXIS_DEFAULTS)
        baseline["valence"] = self.drift_baseline()
        return {
            "version": 2,
            "axes": {k: round(v, 1) for k, v in state["axes"].items()},
            "emotions": emotions,
            "primary": primary,
            "secondary": secondary,
            "needs": {k: round(v, 1) for k, v in state["needs"].items()},
            "body": {k: round(v, 1) for k, v in state["body"].items()},
            "baseline": {k: round(float(v), 1) for k, v in baseline.items()},
            "last_event": state.get("last_event"),
            "updated_at": state.get("updated_at"),
        }

    def values(self):
        """Read-only compatibility projection; never persisted as old dimensions."""
        snap = self.snapshot()
        axes = snap["axes"]
        tags = snap["emotions"]
        base = 30.0
        out = {"base": base, "hunger": snap["body"]["hunger"], "energy": snap["body"]["energy"]}
        for old, (tag, valence, arousal) in LEGACY_EMOTION_MAP.items():
            intensity = float(tags.get(tag, {}).get("intensity", 0))
            out[old] = _clamp(base + intensity * (0.55 if valence >= 0 else 0.45))
        for old, need in LEGACY_NEED_MAP.items():
            out[old] = _clamp(base + snap["needs"].get(need, 0))
        out["joy"] = _clamp(base + max(0, axes["valence"]) * 0.45)
        out["sadness"] = _clamp(base + max(0, -axes["valence"]) * 0.45)
        out["anger"] = _clamp(base + max(0, axes["arousal"] - 45) * 0.7 + max(0, -axes["valence"]) * 0.15)
        return out

    def drift_baseline(self, hour=None):
        if hour is None:
            hour = time.localtime().tm_hour
        points = ((0, -2), (6, -4), (9, 0), (12, 3), (15, 5), (18, 2), (21, -1), (24, -3))
        value = 0.0
        for (h0, v0), (h1, v1) in zip(points, points[1:]):
            if h0 <= int(hour) <= h1:
                ratio = (int(hour) - h0) / max(1, h1 - h0)
                value = v0 + (v1 - v0) * ratio
                break
        return 8.0 + value

    def recent(self, limit=8):
        try:
            rows = self.db.kv_get(self.LOG_KEY, []) or []
        except Exception:
            rows = []
        return rows[-max(1, int(limit)):] if isinstance(rows, list) else []

    def _remember(self, event, note):
        rows = self.recent(12)
        rows.append({"ts": time.time(), "event": str(event), "note": str(note or "")})
        try:
            self.db.kv_set(self.LOG_KEY, rows[-12:])
        except Exception:
            pass

    def _upsert_emotion(self, state, key, delta, cause="", now=None):
        now = float(now or time.time())
        label, valence, arousal, half_life = EMOTION_META.get(key, (key, 0.0, 0.0, 3.0))
        current = state["emotions"].get(key, {})
        old = _clamp(current.get("intensity", 0))
        step = max(-30.0, min(30.0, float(delta)))
        if step >= 0:
            room = max(0.12, 1.0 - old / 115.0)
            intensity = _clamp(old + step * room)
        else:
            intensity = _clamp(old + step)
        if intensity < 0.8:
            state["emotions"].pop(key, None)
            return
        state["emotions"][key] = {
            "label": label, "intensity": round(intensity, 2),
            "cause": str(cause or current.get("cause") or ""),
            "created_at": current.get("created_at", now),
            "updated_at": now, "half_life_hours": half_life,
            "valence": valence, "arousal": arousal,
        }

    def apply(self, event, extra=None, severity=None, physiology=None, relation_weight=None):
        key = str(getattr(event, "value", event))
        rule = EVENT_RULES.get(key)
        if not rule:
            return self.snapshot()
        emotion_deltas, need_deltas, valence, arousal, affinity = rule
        scale = 1.0
        if severity is not None:
            scale *= max(0.25, min(2.0, float(severity) / 5.0))
        if relation_weight is not None:
            scale *= max(0.25, min(2.0, float(relation_weight)))
        if isinstance(physiology, dict):
            fatigue = _clamp(physiology.get("fatigue", 25))
            stress = _clamp(physiology.get("stress", 25))
            if fatigue > 55:
                scale *= 1.0 + min(0.25, (fatigue - 55) / 180)
            if stress > 60 and key in ("chat_insult", "chat_ignored", "money_tight"):
                scale *= 1.0 + min(0.2, (stress - 60) / 200)
        now = time.time()
        cause = EVENT_NOTES.get(key, key)
        for emotion, delta in emotion_deltas.items():
            self._upsert_emotion(self._state, emotion, delta * scale, cause, now)
        for need, delta in need_deltas.items():
            self._state["needs"][need] = _clamp(self._state["needs"].get(need, 0) + delta * scale)
        axes = self._state["axes"]
        axes["valence"] = _signed(axes["valence"] + valence * scale)
        axes["arousal"] = _clamp(axes["arousal"] + arousal * scale)
        axes["affinity"] = _clamp(axes["affinity"] + affinity * scale)
        axes["agency"] = _signed(axes["agency"] + (0.5 if key in ("wish_move", "medical_treated") else 0))
        if isinstance(extra, dict):
            self.bump(extra, note=cause, relation_weight=relation_weight)
        self._state["last_event"] = {"key": key, "cause": cause, "ts": now, "scale": round(scale, 2)}
        self._remember(key, cause)
        return self._save_state()

    def bump(self, steps, note="", relation_weight=None):
        if not isinstance(steps, dict):
            return self.snapshot()
        scale = max(0.0, min(2.0, float(relation_weight if relation_weight is not None else 1.0)))
        now = time.time()
        axes = self._state["axes"]
        for key, raw in steps.items():
            try:
                delta = max(-20.0, min(20.0, float(raw))) * scale
            except (TypeError, ValueError):
                continue
            name = str(getattr(key, "value", key))
            if name in LEGACY_EMOTION_MAP:
                tag, valence, arousal = LEGACY_EMOTION_MAP[name]
                self._upsert_emotion(self._state, tag, delta, note or "互动事件", now)
                axes["valence"] = _signed(axes["valence"] + valence * delta * 0.55)
                axes["arousal"] = _clamp(axes["arousal"] + arousal * delta * 0.35)
            elif name in LEGACY_NEED_MAP:
                need = LEGACY_NEED_MAP[name]
                self._state["needs"][need] = _clamp(self._state["needs"].get(need, 0) + delta)
            elif name in ("valence", "arousal", "agency", "affinity"):
                axes[name] = _signed(axes[name] + delta) if name in ("valence", "agency") else _clamp(axes[name] + delta)
            elif name in ("energy", "hunger"):
                self._state["body"][name] = _clamp(self._state["body"][name] + delta)
            elif name in ("rest", "companionship", "reassurance", "understanding", "closeness", "autonomy", "expression", "resolution", "comfort"):
                self._state["needs"][name] = _clamp(self._state["needs"].get(name, 0) + delta)
            elif name in ("hurt", "longing", "jealousy", "worry", "irritation", "contentment", "relief", "curiosity", "confusion", "surprise", "fatigue", "excitement", "calm", "disappointment", "loneliness", "fear", "anger", "joy", "sadness", "affection", "amusement", "anticipation"):
                self._upsert_emotion(self._state, name, delta, note or "互动事件", now)
                meta = EMOTION_META.get(name, (name, 0, 0, 2))
                axes["valence"] = _signed(axes["valence"] + meta[1] * delta * 0.25)
                axes["arousal"] = _clamp(axes["arousal"] + meta[2] * delta * 0.2)
        self._state["last_event"] = {"key": "direct_bump", "cause": str(note or "状态变化"), "ts": now}
        return self._save_state()

    def decay(self, minutes, sleeping=False, physiology=None):
        try:
            span = max(0.0, float(minutes))
        except (TypeError, ValueError):
            return self.snapshot()
        if span <= 0:
            return self.snapshot()
        hours = span / 60.0
        state = self._state
        now = time.time()
        # Each emotional trace decays independently; sleep accelerates recovery, never erases it.
        for key, item in list(state["emotions"].items()):
            half_life = max(0.25, float(item.get("half_life_hours", 3.0)))
            effective_hours = hours * (1.65 if sleeping else 1.0)
            intensity = float(item.get("intensity", 0)) * math.pow(0.5, effective_hours / half_life)
            if intensity < 1.0:
                state["emotions"].pop(key, None)
            else:
                item["intensity"] = round(intensity, 2)
                item["updated_at"] = now
        # Axes have different inertia: affinity and agency are deliberately slow-moving.
        axes = state["axes"]
        targets = {"valence": self.drift_baseline(), "arousal": 28.0, "agency": 12.0}
        rates = {"valence": 0.055, "arousal": 0.12, "agency": 0.008}
        if sleeping:
            rates = {k: v * 1.7 for k, v in rates.items()}
        for key, target in targets.items():
            factor = 1.0 - math.exp(-rates[key] * hours)
            axes[key] += (target - axes[key]) * factor
        # Needs decay slowly; unresolved needs persist much longer than momentary emotion.
        for key, value in list(state["needs"].items()):
            rate = 0.018 if key in ("companionship", "reassurance", "understanding", "resolution") else 0.035
            if sleeping:
                rate *= 1.2
            state["needs"][key] = _clamp(value * math.exp(-rate * hours))
        state["body"]["hunger"] = _clamp(state["body"]["hunger"] + 0.035 * span)
        state["body"]["energy"] = _clamp(state["body"]["energy"] + (0.8 if sleeping else -0.035) * span)
        state["last_event"] = {"key": "time_tick", "cause": "时间自然流逝", "ts": now}
        return self._save_state()

    def set_physiology(self, hunger=None, energy=None):
        if hunger is not None:
            self._state["body"]["hunger"] = _clamp(hunger)
        if energy is not None:
            self._state["body"]["energy"] = _clamp(energy)
        return self._save_state()

    def voice_urge(self):
        needs = self._state["needs"]
        axes = self._state["axes"]
        score = max(needs.get("reassurance", 0), needs.get("closeness", 0) * 0.8,
                    needs.get("understanding", 0) * 0.7, axes["arousal"] * 0.25)
        return max(0.0, min(1.0, score / 100.0))

    def prompt_summary(self, snap=None, max_chars=180):
        snap = snap or self.snapshot()
        emotions = sorted((snap.get("emotions") or {}).items(),
                          key=lambda pair: float(pair[1].get("intensity", 0)), reverse=True)
        if emotions:
            active = ["%s（%d）" % (item.get("label", key), round(item.get("intensity", 0)))
                      for key, item in emotions[:3] if item.get("intensity", 0) >= 8]
            mood = "、".join(active) if active else "平稳"
        else:
            mood = "平稳"
        needs = snap.get("needs") or {}
        need_labels = {"companionship":"陪伴", "reassurance":"安慰与确定感",
                       "understanding":"理解", "closeness":"亲近", "autonomy":"自主空间",
                       "rest":"休息", "expression":"表达", "resolution":"解决问题"}
        top_needs = sorted(needs.items(), key=lambda pair: pair[1], reverse=True)
        need_text = "、".join(need_labels.get(k, k) for k, v in top_needs[:2] if v >= 18)
        axes = snap.get("axes") or {}
        valence = axes.get("valence", 8)
        arousal = axes.get("arousal", 32)
        state = "偏积极" if valence >= 18 else ("偏低落" if valence <= -15 else "中性")
        energy = (snap.get("body") or {}).get("energy", 65)
        body = "，身体疲惫" if energy < 35 else ""
        result = "情绪：%s；整体感受%s，唤醒度%d%s。" % (mood, state, round(arousal), body)
        if need_text:
            result += "当前更需要：" + need_text + "。"
        return result[:max_chars]

    def reset(self):
        self._state = self._default_state()
        return self._save_state()

    def clear(self):
        return self.reset()
