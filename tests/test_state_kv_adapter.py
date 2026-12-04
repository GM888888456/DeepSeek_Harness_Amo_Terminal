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
from amo_core.state_wiring import _bind_canonical_kv
from heartflow import Desire, DIMENSIONS, Heartflow, HeartflowEvent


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

    def test_heartflow_legacy_snapshot_moves_to_aggregate_and_stays_there(self):
        legacy = {
            dim.value: 30.0 for dim in DIMENSIONS
            if dim not in (Desire.LIBIDO, Desire.REPRODUCTION)
        }
        db = MemoryKV({"heartflow": legacy})
        clock = lambda: 1700000000.0
        state_store = StateStore(db.kv_get, db.kv_set, clock=clock, interval=0)
        engine = StateEngine(state_store.load(), store=state_store, clock=clock)
        adapter = StateBackedKV(db, engine)
        flow = Heartflow(adapter, clock=clock)

        loaded = flow.load()
        self.assertEqual(loaded, {**legacy, "desire_libido": 30.0, "desire_reproduction": 30.0})
        self.assertNotIn("desire_libido", flow.provided_dimensions())
        self.assertNotIn("desire_reproduction", flow.provided_dimensions())
        self.assertEqual(engine.state.emotion["heartflow"]["values"], legacy)

        flow.apply(HeartflowEvent.CHAT_TEASE)
        self.assertIn("desire_libido", flow.provided_dimensions())
        self.assertNotIn("desire_reproduction", flow.provided_dimensions())
        self.assertEqual(db.data["heartflow"], legacy)
        self.assertGreater(
            engine.state.emotion["heartflow"]["values"]["desire_libido"], 30.0
        )
        self.assertIn(
            "desire_libido",
            engine.state.emotion["heartflow"]["provenance"]["provided"],
        )

        engine.save(force=True)
        reloaded_store = StateStore(db.kv_get, db.kv_set, clock=clock, interval=0)
        reloaded_engine = StateEngine(reloaded_store.load(), store=reloaded_store, clock=clock)
        reloaded_flow = Heartflow(StateBackedKV(db, reloaded_engine), clock=clock)
        self.assertEqual(reloaded_flow.values(), flow.values())
        self.assertIn("desire_libido", reloaded_flow.provided_dimensions())

    def test_plugin_binding_shares_one_adapter_with_heartflow(self):
        legacy_days = {"2026-12-05": [{"activity": "旧日程"}]}
        legacy_context = {"2026-12-05": {"scene": "home"}}
        legacy_profile = {"city": "金华"}
        db = MemoryKV({
            "schedule": legacy_days,
            "schedule_ctx": legacy_context,
            "schedule_profile": legacy_profile,
        })
        class Plugin:
            pass
        plugin = Plugin()
        plugin.db = db
        plugin.feelings = Heartflow(db)
        class StateStub:
            def __init__(self):
                self.db = db
                self.schedule = {"2026-12-05": [{"activity": "过期内存副本"}]}
                self.schedule_ctx = {}
                self.schedule_profile = {}
            def _sanitize_schedule(self, value):
                return value
        plugin.state = StateStub()
        engine = StateEngine(AmoState(), clock=lambda: 1700000000.0)
        adapter = _bind_canonical_kv(plugin, engine)
        self.assertIs(plugin._amo_state_kv, adapter)
        self.assertIs(plugin.feelings.db, adapter)
        self.assertIs(plugin.db, adapter)
        self.assertIs(plugin.state.db, adapter)
        self.assertIs(adapter.engine, engine)
        self.assertEqual(plugin.state.schedule, legacy_days)
        self.assertEqual(plugin.state.schedule_ctx, legacy_context)
        self.assertEqual(plugin.state.schedule_profile, legacy_profile)

    def test_schedule_legacy_keys_import_and_write_to_aggregate(self):
        legacy_days = {"2026-12-05": [{"start": "09:00", "end": "10:00", "activity": "工作"}]}
        sql_days = {
            "2000-01-01": [{"start": "08:00", "end": "09:00", "detail": "旧详情"}],
            "2026-12-04": [{"start": "08:00", "end": "09:00", "activity": "旧 SQL 日程"}],
            "2026-12-05": [{"start": "08:00", "end": "09:00", "activity": "SQL 旧版本"}],
        }
        legacy_context = {"2026-12-05": {"weather": "晴"}}
        legacy_profile = {"city": "金华", "workday": ["09:00", "18:00"]}
        class ScheduleKV(MemoryKV):
            def list_schedules(self):
                return copy.deepcopy(sql_days)
        db = ScheduleKV({
            "schedule": legacy_days,
            "schedule_ctx": legacy_context,
            "schedule_profile": legacy_profile,
            "schedule_full_2000-01-01": [{"hour": "08", "detail": "旧全量详情"}],
            "schedule_full_2026-12-04": [{"hour": "08", "detail": "历史详情"}],
            "schedule_version": "legacy-v3",
        })
        merged_days = {**sql_days, **legacy_days}
        clock = lambda: 1700000000.0
        state_store = StateStore(db.kv_get, db.kv_set, clock=clock, interval=0)
        engine = StateEngine(state_store.load(), store=state_store, clock=clock)
        adapter = StateBackedKV(db, engine)

        self.assertEqual(adapter.kv_get("schedule"), merged_days)
        self.assertEqual(adapter.kv_get("schedule_ctx"), legacy_context)
        self.assertEqual(adapter.kv_get("schedule_profile"), legacy_profile)
        self.assertEqual(adapter.kv_get("schedule_version"), "legacy-v3")
        self.assertEqual(adapter.get_schedule("2000-01-01"), sql_days["2000-01-01"])
        self.assertEqual(adapter.get_schedule("2026-12-04"), sql_days["2026-12-04"])
        self.assertEqual(adapter.get_schedule("2026-12-05"), legacy_days["2026-12-05"])
        self.assertEqual(
            adapter.kv_get("schedule_full_2026-12-04"),
            [{"hour": "08", "detail": "历史详情"}],
        )
        self.assertTrue(engine.state.get("schedule_meta")["legacy_imported"])
        adapter.fade_schedules(7)
        self.assertNotIn("detail", engine.state.schedule["days"]["2000-01-01"][0])
        self.assertNotIn("detail", adapter.kv_get("schedule_full_2000-01-01")[0])
        adapter.purge_schedules(14)
        self.assertNotIn("2000-01-01", engine.state.schedule["days"])
        self.assertNotIn("2000-01-01", engine.state.schedule["full"])

        updated = {
            "2026-12-04": sql_days["2026-12-04"],
            "2026-12-05": [{"start": "10:00", "end": "11:00", "activity": "开会"}],
        }
        adapter.save_schedule("2026-12-05", updated["2026-12-05"])
        adapter.kv_set("schedule", updated)
        self.assertEqual(engine.state.schedule["days"], updated)
        self.assertEqual(adapter.list_schedules(), updated)
        adapter.kv_set("schedule_full_2026-12-05", [{"hour": "10", "detail": "当日详情"}])
        self.assertEqual(adapter.kv_get("schedule_full_2026-12-05"), [{"hour": "10", "detail": "当日详情"}])
        adapter.kv_set("schedule_version", "unified-v1")
        self.assertEqual(adapter.kv_get("schedule_version"), "unified-v1")
        self.assertEqual(db.data["schedule"], legacy_days)

        engine.save(force=True)
        reloaded_store = StateStore(db.kv_get, db.kv_set, clock=clock, interval=0)
        reloaded_engine = StateEngine(reloaded_store.load(), store=reloaded_store, clock=clock)
        reloaded_adapter = StateBackedKV(db, reloaded_engine)
        self.assertEqual(reloaded_adapter.kv_get("schedule"), updated)

    def test_adapter_forwards_non_schedule_amo_db_methods(self):
        class StoreWithMethod(MemoryKV):
            def get_diary(self, day, hour):
                return "%s-%s" % (day, hour)
        db = StoreWithMethod()
        engine = StateEngine(AmoState(), clock=lambda: 1700000000.0)
        adapter = StateBackedKV(db, engine)
        self.assertEqual(adapter.get_diary("2026-12-05", "09"), "2026-12-05-09")

    def test_invalid_snapshot_is_not_written(self):
        db = MemoryKV()
        engine = StateEngine(AmoState(), clock=lambda: 1700000000.0)
        store = StateBackedKV(db, engine)
        with self.assertRaises(ValueError):
            store.kv_set("mental_state", {"inner": {}})


if __name__ == "__main__":
    unittest.main()
