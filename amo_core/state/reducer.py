# -*- coding: utf-8 -*-
"""状态归约器（Reducer）2026-12-04。

    event → 改 AmoState → 派生新事件

所有领域计算器都在这里接线；判断（要不要说话）不在这里。
"""

from __future__ import annotations

import copy
import math
import time

from . import event as E
from . import transition
from .vectors import SOUL_DEFAULTS, STATE_DEFAULTS, merge_vector
from .domains import activity as activity_domain
from .domains import behavior as behavior_domain
from .domains import conversation as conversation_domain
from .domains import emotion as emotion_domain
from .domains import relation as relation_domain
from .domains import social as social_domain
from .domains import world as world_domain

_STATUS_EVENT = {
    transition.INCOMING: E.CONVERSATION_STARTED,
    transition.ACTIVE: E.CONVERSATION_ACTIVE,
    transition.FLOWING: E.CONVERSATION_FLOWING,
    transition.CLOSING: E.CONVERSATION_CLOSING,
    transition.ENDED: E.CONVERSATION_ENDED,
}


def _valid_vector_value(value) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError, OverflowError):
        return False


def _at(event) -> float:
    try:
        return float(event.at or time.time())
    except (TypeError, ValueError):
        return time.time()


def reduce(state, event, *, clock=None) -> list[E.Event]:
    """把一条事件写进状态树，返回它派生出来的事件。"""
    kind = str(getattr(event, "kind", "") or "")
    now = _at(event)
    out: list[E.Event] = []

    if kind == E.USER_MESSAGE:
        umo = str(event.get("umo") or "")
        conv = state.conversation
        result = conversation_domain.note_user(
            conv, umo, now=now,
            uid=str(event.get("uid") or ""),
            text=str(event.get("text") or ""),
            addressed=bool(event.get("addressed")),
            group=bool(event.get("group")),
        )
        social_domain.note_contact(state.social, now=now, umo=umo)
        if result.get("changed"):
            mapped = _STATUS_EVENT.get(result.get("status") or "")
            if mapped:
                out.append(E.Event(mapped, at=now, source="conversation",
                                   payload={"umo": umo, "status": result.get("status"),
                                            "prev": result.get("prev")}))
        if result.get("started"):
            out.append(E.Event(E.CONVERSATION_STARTED, at=now, source="conversation",
                               payload={"umo": umo}))
        snap = event.get("snap")
        if isinstance(snap, dict) and snap:
            world_domain.sync(state.world, snap, now)
            activity_domain.sync(state.activity, snap, now, result.get("status") or "")
            profile = event.get("profile")
            if isinstance(profile, dict) and profile:
                relation_domain.sync(state.relation, profile, now=now)

    elif kind == E.BOT_MESSAGE:
        umo = str(event.get("umo") or "")
        result = conversation_domain.note_bot(state.conversation, umo, now=now,
                                              text=str(event.get("text") or ""))
        social_domain.note_contact(state.social, now=now, umo=umo)
        if result.get("changed") and result.get("status") == transition.ACTIVE:
            out.append(E.Event(E.CONVERSATION_ACTIVE, at=now, source="conversation",
                               payload={"umo": umo, "status": transition.ACTIVE}))

    elif kind in (E.SCENE_CHANGED, E.SCHEDULE_CHANGED, E.ACTIVITY_CHANGED):
        snap = event.get("snap")
        if isinstance(snap, dict) and snap:
            world_domain.sync(state.world, snap, now)
            status = conversation_domain.busy(state.conversation, now, window=600).get("status") or ""
            activity_domain.sync(state.activity, snap, now, status, asleep=event.get("asleep"))

    elif kind == E.EMOTION_CHANGED:
        emotion_domain.sync(state.emotion, event.get("inner") or {},
                            mood=str(event.get("mood") or ""), now=now)

    elif kind in (E.MENTAL_STATE_SNAPSHOT_IMPORTED, E.MENTAL_STATE_SNAPSHOT_CHANGED):
        data = event.get("data")
        if isinstance(data, dict) and isinstance(data.get("emotion"), dict):
            state.emotion["mental_state"] = copy.deepcopy(data)
            state.emotion["mental_state_source"] = str(
                event.get("source") or ("legacy_kv" if kind == E.MENTAL_STATE_SNAPSHOT_IMPORTED else "mental_state")
            )
            state.emotion["mental_state_at"] = now

    elif kind == E.HEARTFLOW_SNAPSHOT_IMPORTED:
        values = event.get("values")
        provenance = event.get("provenance")
        if isinstance(values, dict):
            state.emotion["heartflow"] = {
                "values": copy.deepcopy(values),
                "provenance": copy.deepcopy(provenance) if isinstance(provenance, dict) else {},
            }
            state.emotion["heartflow_source"] = str(event.get("source") or "legacy_kv")
            state.emotion["heartflow_at"] = now

    elif kind == E.HEARTFLOW_SNAPSHOT_CHANGED:
        field = str(event.get("field") or "")
        data = event.get("data")
        current = state.emotion.setdefault("heartflow", {"values": {}, "provenance": {}})
        if field == "values" and isinstance(data, dict):
            current["values"] = copy.deepcopy(data)
        elif field == "provenance" and isinstance(data, dict):
            current["provenance"] = copy.deepcopy(data)
        if field in ("values", "provenance"):
            state.emotion["heartflow_source"] = str(event.get("source") or "heartflow")
            state.emotion["heartflow_at"] = now

    elif kind == E.SCHEDULE_DATA_IMPORTED:
        days = event.get("days")
        context = event.get("context")
        profile = event.get("profile")
        full = event.get("full")
        version = event.get("version")
        if isinstance(days, dict):
            state.schedule["days"] = copy.deepcopy(days)
        if isinstance(context, dict):
            state.schedule["context"] = copy.deepcopy(context)
        if isinstance(profile, dict):
            state.schedule["profile"] = copy.deepcopy(profile)
        if isinstance(full, dict):
            state.schedule["full"] = copy.deepcopy(full)
        state.schedule["updated_at"] = now
        state.data["schedule_meta"] = {
            "legacy_imported": True,
            "version": str(version or ""),
            "source": str(event.get("source") or "legacy_kv"),
            "updated_at": now,
        }

    elif kind == E.SCHEDULE_DATA_CHANGED:
        field = str(event.get("field") or "")
        data = event.get("data")
        if field in ("days", "full", "context", "profile") and isinstance(data, dict):
            state.schedule[field] = copy.deepcopy(data)
            state.schedule["updated_at"] = now
        elif field == "full_day" and isinstance(data, list):
            day = str(event.get("day") or "")
            if day:
                state.schedule.setdefault("full", {})[day] = copy.deepcopy(data)
                state.schedule["updated_at"] = now
        elif field == "version":
            meta = dict(state.data.get("schedule_meta") or {})
            meta["version"] = str(data or "")
            state.data["schedule_meta"] = meta
        if field in ("days", "full", "context", "profile", "full_day", "version"):
            meta = dict(state.data.get("schedule_meta") or {})
            meta.update({
                "legacy_imported": True,
                "source": str(event.get("source") or "schedule"),
                "updated_at": now,
            })
            state.data["schedule_meta"] = meta

    elif kind == E.SOUL_PROFILE_CHANGED:
        patch = event.get("values") or {}
        state.data["soul"] = merge_vector(state.data.get("soul"), patch, SOUL_DEFAULTS)
        meta = dict(state.data.get("soul_meta") or {})
        provided = set(meta.get("provided") or ())
        if isinstance(patch, dict):
            provided.update(
                key for key, value in patch.items()
                if key in SOUL_DEFAULTS and _valid_vector_value(value)
            )
        source = str(event.get("source") or "runtime")
        provenance = dict(meta.get("provenance") or {})
        evidence = event.get("evidence") if isinstance(event.get("evidence"), dict) else {}
        verified = set(meta.get("verified") or ())
        for key in (patch if isinstance(patch, dict) else ()):
            if key not in SOUL_DEFAULTS:
                continue
            if not _valid_vector_value(patch.get(key)):
                # 无效 patch 被 merge_vector 忽略；保留上一次有效值及其证据。
                continue
            record = evidence.get(key)
            if not isinstance(record, dict):
                verified.discard(key)
                provenance[key] = {"source": source, "updated_at": now}
                continue
            evidence_ref = str(record.get("ref") or "").strip()[:256]
            method = str(record.get("method") or "").strip()
            confidence = record.get("confidence")
            try:
                confidence_value = float(confidence)
            except (TypeError, ValueError, OverflowError):
                confidence_value = None
            valid_confidence = (
                not isinstance(confidence, bool)
                and isinstance(confidence, (int, float))
                and confidence_value is not None
                and math.isfinite(confidence_value)
                and 0.0 <= confidence_value <= 1.0
            )
            if evidence_ref and method in {"explicit", "user_confirmed", "observed", "derived"} and valid_confidence and confidence_value >= 0.6:
                verified.add(key)
                provenance[key] = {
                    "source": source, "updated_at": now,
                    "evidence_ref": evidence_ref,
                    "method": method,
                    "confidence": round(confidence_value, 4),
                }
            else:
                verified.discard(key)
                provenance[key] = {"source": source, "updated_at": now}
        complete = set(SOUL_DEFAULTS).issubset(verified)
        meta.update({
            "provided": sorted(provided),
            "verified": sorted(verified),
            "provenance": provenance,
            "initialized": complete,
            "has_data": bool(verified),
            "complete": complete,
            "coverage": len(verified),
            "source": source,
            "updated_at": now,
        })
        state.data["soul_meta"] = meta

    elif kind == E.STATE_VECTOR_CHANGED:
        patch = event.get("values") or {}
        state.data["state_vector"] = merge_vector(state.data.get("state_vector"), patch, STATE_DEFAULTS)
        meta = dict(state.data.get("state_meta") or {})
        provided = set(meta.get("provided") or ())
        if isinstance(patch, dict):
            provided.update(
                key for key, value in patch.items()
                if key in STATE_DEFAULTS and _valid_vector_value(value)
            )
        source = str(event.get("source") or "runtime")
        provenance = dict(meta.get("provenance") or {})
        if isinstance(patch, dict):
            for key, value in patch.items():
                if key in STATE_DEFAULTS and _valid_vector_value(value):
                    provenance[key] = {"source": source, "updated_at": now}
        complete = set(STATE_DEFAULTS).issubset(provided)
        meta.update({
            "provided": sorted(provided),
            "provenance": provenance,
            "initialized": complete,
            "has_data": bool(provided),
            "complete": complete,
            "coverage": len(provided),
            "source": source,
            "updated_at": now,
        })
        state.data["state_meta"] = meta

    elif kind == E.RELATION_CHANGED:
        relation_domain.sync(state.relation, event.get("profile") or {}, now=now)

    elif kind == E.SLEEP_CHANGED:
        state.behavior["asleep"] = bool(event.get("asleep"))
        state.behavior["asleep_at"] = now
        umo = str(event.get("umo") or "")
        if event.get("asleep") and umo:
            conversation_domain.note_bot(state.conversation, umo, now=now)

    elif kind == E.ACTION_STARTED:
        behavior_domain.enter(state.behavior, str(event.get("action") or ""),
                              now=now, payload=event.get("payload") or {})
        social_domain.note_contact(state.social, now=now, umo=str(event.get("umo") or ""))

    elif kind in (E.ACTION_COMPLETED, E.ACTION_FAILED, E.ACTION_CANCELLED):
        behavior_domain.finish(state.behavior, str(event.get("action") or ""),
                               now=now, ok=(kind == E.ACTION_COMPLETED))
        umo = str(event.get("umo") or "")
        if kind == E.ACTION_COMPLETED and event.get("spoke") and umo:
            conversation_domain.note_bot(state.conversation, umo, now=now)

    elif kind == E.PROACTIVE_REQUESTED:
        social_domain.note_pending(state.social, str(event.get("uid") or ""),
                                   kind=str(event.get("what") or ""), now=now)

    elif kind == E.OPPORTUNITY_DECIDED:
        behavior_domain.set_opportunities(state.behavior, event.get("items") or [], now=now)

    state.touch(now)
    return out


__all__ = ["reduce"]
