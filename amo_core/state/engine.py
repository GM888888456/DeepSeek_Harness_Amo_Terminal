# -*- coding: utf-8 -*-
"""StateEngine：状态树 + 事件总线 + 落盘。

插件里只放一个实例（``self.amo_state``），别的模块都通过它读写「现在」。
"""

from __future__ import annotations

import time

from .event import (
    Event, EventBus, MENTAL_STATE_SNAPSHOT_IMPORTED, MENTAL_STATE_SNAPSHOT_CHANGED,
    HEARTFLOW_SNAPSHOT_IMPORTED, SCHEDULE_DATA_IMPORTED,
)
from .model import AmoState
from .reducer import reduce


class StateEngine:
    def __init__(self, state: AmoState, *, store=None, clock=None, logger=None):
        self.state = state or AmoState()
        self.clock = clock or time.time
        self.store = store
        self.logger = logger
        self.bus = EventBus(clock=self.clock, on_error=self._on_error)
        self.bus.subscribe("*", self._reduce)

    def _on_error(self, event, exc):
        if self.logger:
            try:
                self.logger.debug("[state] 处理 %s 失败: %s" % (event.kind, exc))
            except Exception:
                pass

    def _reduce(self, event, state):
        return reduce(state, event)

    # --- 写入 -------------------------------------------------------------
    def emit(self, event_or_kind, **payload) -> list[Event]:
        if isinstance(event_or_kind, Event):
            event = event_or_kind
        else:
            event = Event(str(event_or_kind or ""), at=float(self.clock()), payload=payload)
        processed = self.bus.emit(event, self.state)
        if self.store is not None:
            self.store.mark_dirty()
            force_persist = event.kind in (
                MENTAL_STATE_SNAPSHOT_IMPORTED, MENTAL_STATE_SNAPSHOT_CHANGED,
                HEARTFLOW_SNAPSHOT_IMPORTED, SCHEDULE_DATA_IMPORTED,
            )
            persisted = self.store.save(self.state, force=force_persist)
            if force_persist and not persisted:
                raise RuntimeError("failed to persist imported canonical state snapshot")
        return processed

    def note_user(self, umo, *, uid="", text="", addressed=False, group=False, snap=None, profile=None):
        return self.emit("USER_MESSAGE", umo=str(umo or ""), uid=str(uid or ""),
                         text=str(text or ""), addressed=bool(addressed),
                         group=bool(group), snap=snap, profile=profile)

    def update_soul(self, values, *, source="runtime", evidence=None) -> list[Event]:
        """更新人格基线；只有带可追溯证据的维度才计入灵魂校准覆盖率。"""
        return self.emit("SOUL_PROFILE_CHANGED", values=dict(values or {}),
                         source=str(source or "runtime"),
                         evidence=dict(evidence or {}))

    def update_state_vector(self, values, *, source="runtime") -> list[Event]:
        """更新当下状态向量；未提供的维度保持原值。"""
        return self.emit("STATE_VECTOR_CHANGED", values=dict(values or {}),
                         source=str(source or "runtime"))

    def note_bot(self, umo, *, text=""):
        return self.emit("BOT_MESSAGE", umo=str(umo or ""), text=str(text or ""))

    def sleep(self, asleep: bool, *, umo="") -> list[Event]:
        return self.emit("SLEEP_CHANGED", asleep=bool(asleep), umo=str(umo or ""))

    def action(self, kind, action, *, umo="", payload=None, spoke=False) -> list[Event]:
        return self.emit(kind, action=str(action or ""), umo=str(umo or ""),
                         payload=dict(payload or {}), spoke=bool(spoke))

    # --- 读取 -------------------------------------------------------------
    def info(self, umo="") -> dict:
        from .snapshot import snapshot
        return snapshot(self.state, umo=umo, now=self.clock(), bus=self.bus)

    def save(self, force: bool = False) -> bool:
        if self.store is None:
            return False
        return self.store.save(self.state, force=force)


__all__ = ["StateEngine"]
