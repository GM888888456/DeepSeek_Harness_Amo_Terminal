# -*- coding: utf-8 -*-
"""将 MentalState 的 KV 接口桥接到唯一 AmoState 聚合。

迁移策略：
- 首次读取时优先读 AmoState；若不存在，从旧 mental_state KV 只读导入。
- 后续写入只写入 AmoState，不再覆盖旧 KV。
- 旧 KV 暂时保留，直到完成备份、对账和正式退役。
"""

from __future__ import annotations

import copy
import json


LEGACY_KEY = "mental_state"


class StateBackedKV:
    """兼容 MentalState 的 kv_get/kv_set 接口，但由 StateEngine 持有数据。"""

    def __init__(self, legacy_store, engine):
        self.legacy_store = legacy_store
        self.engine = engine

    def kv_get(self, key, default=None):
        if str(key) != LEGACY_KEY:
            return self.legacy_store.kv_get(key, default)
        emotion = self.engine.state.emotion
        current = emotion.get("mental_state")
        if isinstance(current, dict) and current.get("emotion"):
            return copy.deepcopy(current)

        legacy = self.legacy_store.kv_get(LEGACY_KEY, default)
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
                # 读迁移失败不阻断聊天：仍把旧快照交给 MentalState，
                # 但 StateEngine 会保留 dirty，后续事件/退出时继续落盘。
                pass
            return copy.deepcopy(legacy)
        return legacy

    def kv_set(self, key, value):
        if str(key) != LEGACY_KEY:
            return self.legacy_store.kv_set(key, value)
        if not isinstance(value, dict) or not value.get("emotion"):
            raise ValueError("mental_state snapshot must be a valid state dictionary")
        self.engine.emit(
            "MENTAL_STATE_SNAPSHOT_CHANGED",
            data=value,
            source="mental_state",
        )
        return None


__all__ = ["StateBackedKV", "LEGACY_KEY"]
