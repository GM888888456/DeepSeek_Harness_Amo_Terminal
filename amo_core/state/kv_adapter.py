# -*- coding: utf-8 -*-
"""将 MentalState 与 Heartflow 的 KV 接口桥接到唯一 AmoState 聚合。

迁移策略：
- 首次读取时优先读 AmoState；若不存在，从旧 KV 只读导入。
- 后续写入只写入 AmoState，不再覆盖旧 KV。
- heartflow_log 等历史事件日志仍由旧存储托管，后续再迁入时间线。
- 旧 KV 暂时保留，直到完成备份、对账和正式退役。
"""

from __future__ import annotations

import copy
import json


MENTAL_STATE_KEY = "mental_state"
HEARTFLOW_KEY = "heartflow"
HEARTFLOW_PROVENANCE_KEY = "heartflow_dimensions_v1"
SCHEDULE_KEYS = {"schedule": "days", "schedule_ctx": "context", "schedule_profile": "profile"}


class StateBackedKV:
    """兼容旧 kv_get/kv_set 接口，但由 StateEngine 持有当前状态。"""

    def __init__(self, legacy_store, engine):
        self.legacy_store = legacy_store
        self.engine = engine

    def _load_heartflow(self):
        emotion = self.engine.state.emotion
        current = emotion.get("heartflow")
        if isinstance(current, dict) and isinstance(current.get("values"), dict) and current["values"]:
            return current
        try:
            values = self.legacy_store.kv_get(HEARTFLOW_KEY, None)
            provenance = self.legacy_store.kv_get(HEARTFLOW_PROVENANCE_KEY, None)
        except Exception:
            return current if isinstance(current, dict) else {}
        if isinstance(values, dict) and values:
            try:
                self.engine.emit(
                    "HEARTFLOW_SNAPSHOT_IMPORTED",
                    values=values,
                    provenance=provenance if isinstance(provenance, dict) else {},
                    source="legacy_kv",
                )
            except Exception:
                # 读取不中断聊天；聚合 store 保留 dirty，后续事件或退出时再落盘。
                pass
            return {
                "values": copy.deepcopy(values),
                "provenance": copy.deepcopy(provenance) if isinstance(provenance, dict) else {},
            }
        return current if isinstance(current, dict) else {}

    def ensure_schedule_imported(self):
        """首次从旧 KV 导入日程三件套；之后始终以 AmoState 为准。"""
        meta = self.engine.state.get("schedule_meta") or {}
        if meta.get("legacy_imported"):
            return self.engine.state.schedule
        try:
            days = self.legacy_store.kv_get("schedule", {}) or {}
            context = self.legacy_store.kv_get("schedule_ctx", {}) or {}
            profile = self.legacy_store.kv_get("schedule_profile", {}) or {}
        except Exception:
            days, context, profile = {}, {}, {}
        self.engine.emit(
            "SCHEDULE_DATA_IMPORTED",
            days=days if isinstance(days, dict) else {},
            context=context if isinstance(context, dict) else {},
            profile=profile if isinstance(profile, dict) else {},
            source="legacy_kv",
        )
        return self.engine.state.schedule

    def kv_get(self, key, default=None):
        key = str(key)
        if key == MENTAL_STATE_KEY:
            emotion = self.engine.state.emotion
            current = emotion.get("mental_state")
            if isinstance(current, dict) and current.get("emotion"):
                return copy.deepcopy(current)

            legacy = self.legacy_store.kv_get(MENTAL_STATE_KEY, default)
            if isinstance(legacy, str):
                try:
                    legacy = json.loads(legacy)
                except Exception:
                    return legacy
            if isinstance(legacy, dict) and legacy.get("emotion"):
                try:
                    self.engine.emit(
                        "MENTAL_STATE_SNAPSHOT_IMPORTED",
                        data=legacy,
                        source="legacy_kv",
                    )
                except Exception:
                    # 读迁移失败不阻断聊天，仍将旧快照交给 MentalState。
                    pass
                return copy.deepcopy(legacy)
            return legacy

        if key in (HEARTFLOW_KEY, HEARTFLOW_PROVENANCE_KEY):
            current = self._load_heartflow()
            field = "values" if key == HEARTFLOW_KEY else "provenance"
            value = current.get(field) if isinstance(current, dict) else None
            if isinstance(value, dict) and value:
                return copy.deepcopy(value)
            return copy.deepcopy(value) if isinstance(value, dict) else default

        if key in SCHEDULE_KEYS:
            schedule = self.ensure_schedule_imported()
            value = schedule.get(SCHEDULE_KEYS[key], {})
            return copy.deepcopy(value) if isinstance(value, dict) else default

        return self.legacy_store.kv_get(key, default)

    def kv_set(self, key, value):
        key = str(key)
        if key == MENTAL_STATE_KEY:
            if not isinstance(value, dict) or not value.get("emotion"):
                raise ValueError("mental_state snapshot must be a valid state dictionary")
            self.engine.emit(
                "MENTAL_STATE_SNAPSHOT_CHANGED",
                data=value,
                source="mental_state",
            )
            return None

        if key == HEARTFLOW_KEY:
            if not isinstance(value, dict):
                raise ValueError("heartflow values must be a dictionary")
            self.engine.emit(
                "HEARTFLOW_SNAPSHOT_CHANGED",
                field="values",
                data=value,
                source="heartflow",
            )
            return None

        if key == HEARTFLOW_PROVENANCE_KEY:
            if not isinstance(value, dict):
                raise ValueError("heartflow provenance must be a dictionary")
            self.engine.emit(
                "HEARTFLOW_SNAPSHOT_CHANGED",
                field="provenance",
                data=value,
                source="heartflow",
            )
            return None

        if key in SCHEDULE_KEYS:
            if not isinstance(value, dict):
                raise ValueError("schedule state fields must be dictionaries")
            self.engine.emit(
                "SCHEDULE_DATA_CHANGED",
                field=SCHEDULE_KEYS[key],
                data=value,
                source="schedule",
            )
            return None

        return self.legacy_store.kv_set(key, value)

    def __getattr__(self, name):
        # 其余 AmoDB 查询/写入方法原样透传，避免替换 KV 门面破坏旧调用方。
        return getattr(self.legacy_store, name)

    def __setattr__(self, name, value):
        if name in ("legacy_store", "engine"):
            object.__setattr__(self, name, value)
            return
        legacy = self.__dict__.get("legacy_store")
        if legacy is not None and hasattr(legacy, name):
            setattr(legacy, name, value)
            return
        object.__setattr__(self, name, value)


__all__ = [
    "StateBackedKV", "MENTAL_STATE_KEY", "HEARTFLOW_KEY",
    "HEARTFLOW_PROVENANCE_KEY", "SCHEDULE_KEYS",
]
