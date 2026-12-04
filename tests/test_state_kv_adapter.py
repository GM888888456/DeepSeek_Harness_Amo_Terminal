# -*- coding: utf-8 -*-
"""State-backed persistence adapter tests for MentalState."""

from __future__ import annotations

import copy
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from amo_core.state import AmoState, StateEngine, StateStore
from amo_core.state.kv_adapter import StateBackedKV
from amo_core.mental_state import MentalState


class MemoryKV:
    def __init__(self, data=None):
        self.data = copy.deepcopy(data or {})

    def kv_get(self, key, default=None):
        return copy.deepcopy(self.data.get(key, default))

    def kv_set(self, key, value):
        self.data[key] = copy.deepcopy(value)


class MentalStateAdapterTest(unittest.TestCase):
    def test_legacy_snapshot_is_imported_once_into_aggregate(self):
        legacy = {
            "version": 3,
            "emotion": {"state": "愉悦", "intensity": 0.72, "trend": 1},
            "inner": {"pleasure": 0.81, "attachment": 0.69},
            "physiology": {"energy": 0.63, "fatigue": 0.2},
        }
        db = MemoryKV({"mental_state": legacy})
        engine = StateEngine(AmoState(), clock=lambda: 1700000000.0)
        store = StateBackedKV(db, engine)

        loaded = store.kv_get("mental_state")
        self.assertEqual(loaded, legacy)
        self.assertEqual(engine.state.emotion["mental_state"], legacy)
        self.assertEqual(engine.state.emotion["mental_state_source"], "legacy_kv")
        self.assertEqual(engine.info()["emotion"]["mental_state"]["state"], "愉悦")

    def test_future_writes_go_to_aggregate_not_legacy_kv(self):
        legacy = {
            "version": 3,
            "emotion": {"state": "平静", "intensity": 0.32},
            "inner": {"pleasure": 0.55},
        }
        db = MemoryKV({"mental_state": legacy})
        engine = StateEngine(AmoState(), clock=lambda: 1700000000.0)
        store = StateBackedKV(db, engine)
        store.kv_get("mental_state")

        updated = {
            "version": 3,
            "emotion": {"state": "烦躁", "intensity": 0.64},
            "inner": {"pleasure": 0.31},
        }
        store.kv_set("mental_state", updated)
        self.assertEqual(engine.state.emotion["mental_state"], updated)
        self.assertEqual(engine.state.emotion["mental_state_source"], "mental_state")
        self.assertEqual(db.data["mental_state"], legacy)

    def test_mental_state_writes_are_durably_saved_under_amo_state_key(self):
        legacy = {
            "version": 3,
            "emotion": {"state": "平静", "intensity": 0.32},
            "inner": {"pleasure": 0.55},
        }
        db = MemoryKV({"mental_state": legacy})
        clock = lambda: 1700000000.0
        state_store = StateStore(db.kv_get, db.kv_set, clock=clock, interval=0)
        engine = StateEngine(state_store.load(), store=state_store, clock=clock)
        adapter = StateBackedKV(db, engine)
        adapter.kv_get("mental_state")
        updated = {
            "version": 3,
            "emotion": {"state": "愉悦", "intensity": 0.71},
            "inner": {"pleasure": 0.82},
        }
        adapter.kv_set("mental_state", updated)
        self.assertEqual(db.data["amo_state_v1"]["emotion"]["mental_state"], updated)
        self.assertEqual(db.data["mental_state"], legacy)

        reloaded_store = StateStore(db.kv_get, db.kv_set, clock=clock, interval=0)
        reloaded_engine = StateEngine(reloaded_store.load(), store=reloaded_store, clock=clock)
        reloaded_adapter = StateBackedKV(db, reloaded_engine)
        self.assertEqual(reloaded_adapter.kv_get("mental_state"), updated)

    def test_mental_state_flush_persists_pending_changes(self):
        db = MemoryKV()
        clock = lambda: 1700000000.0
        engine = StateEngine(AmoState(), clock=clock)
        adapter = StateBackedKV(db, engine)
        mental = MentalState(adapter, now=clock)
        mental.data = {
            "version": 3,
            "schema_version": 3,
            "emotion": {"state": "低落", "intensity": 0.61, "trend": -1},
            "inner": {"pleasure": 0.28},
        }
        mental._dirty = True
        self.assertTrue(mental.flush())
        self.assertEqual(engine.state.emotion["mental_state"]["emotion"]["state"], "低落")
        self.assertFalse(mental._dirty)

    def test_failed_canonical_write_keeps_mental_state_dirty(self):
        class BrokenKV(MemoryKV):
            def kv_set(self, key, value):
                if key == "amo_state_v1":
                    raise OSError("disk full")
                super().kv_set(key, value)

        db = BrokenKV()
        clock = lambda: 1700000000.0
        state_store = StateStore(db.kv_get, db.kv_set, clock=clock, interval=0)
        engine = StateEngine(state_store.load(), store=state_store, clock=clock)
        adapter = StateBackedKV(db, engine)
        mental = MentalState(adapter, now=clock)
        mental.data = {
            "version": 3, "schema_version": 3,
            "emotion": {"state": "低落", "intensity": 0.61},
            "inner": {"pleasure": 0.28},
        }
        mental._dirty = True
        self.assertFalse(mental.flush())
        self.assertTrue(mental._dirty)

    def test_invalid_snapshot_is_not_written(self):
        db = MemoryKV()
        engine = StateEngine(AmoState(), clock=lambda: 1700000000.0)
        store = StateBackedKV(db, engine)
        with self.assertRaises(ValueError):
            store.kv_set("mental_state", {"inner": {}})


if __name__ == "__main__":
    unittest.main()
