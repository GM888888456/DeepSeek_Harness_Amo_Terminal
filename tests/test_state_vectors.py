# -*- coding: utf-8 -*-
"""Canonical soul/state dual-vector contract tests."""

from __future__ import annotations

import os
import sys
import unittest


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from amo_core.state import AmoState, StateEngine
from heartflow import Desire, DIMENSIONS, EVENT_DELTAS, Heartflow, HeartflowEvent
from amo_core.state.vectors import (
    SOUL_DIMENSIONS, STATE_DIMENSIONS, normalize_vector,
    SOUL_DEFAULTS, STATE_DEFAULTS, state_from_heartflow, state_from_mental,
)


class DualVectorTest(unittest.TestCase):
    def test_defaults_have_two_nine_axis_vectors(self):
        state = AmoState()
        self.assertEqual(len(state.soul), 9)
        self.assertEqual(len(state.state_vector), 9)
        self.assertEqual(len(SOUL_DIMENSIONS), 9)
        self.assertEqual(len(STATE_DIMENSIONS), 9)

    def test_vector_updates_are_partial_and_bounded(self):
        engine = StateEngine(AmoState(), clock=lambda: 1700000000.0)
        engine.emit("SOUL_PROFILE_CHANGED", values={
            "empathy": 0.91, "morality": 1.4, "unknown": 0.99,
        })
        engine.emit("STATE_VECTOR_CHANGED", values={
            "libido": 0.82, "reproduction": -0.5, "joy": 0.7,
        })
        self.assertEqual(engine.state.soul["empathy"], 0.91)
        self.assertEqual(engine.state.soul["morality"], 1.0)
        self.assertNotIn("unknown", engine.state.soul)
        self.assertEqual(engine.state.state_vector["libido"], 0.82)
        self.assertEqual(engine.state.state_vector["reproduction"], 0.0)
        self.assertEqual(engine.state.state_vector["energy"], STATE_DEFAULTS["energy"])
        self.assertFalse(engine.state.data["soul_meta"]["initialized"])
        self.assertFalse(engine.state.data["state_meta"]["initialized"])

    def test_engine_has_explicit_vector_update_methods(self):
        engine = StateEngine(AmoState(), clock=lambda: 1700000000.0)
        engine.update_soul({"empathy": 0.8}, source="profile")
        engine.update_state_vector({"joy": 0.9}, source="heartflow")
        self.assertEqual(engine.state.soul["empathy"], 0.8)
        self.assertEqual(engine.state.state_vector["joy"], 0.9)
        self.assertEqual(engine.state.data["soul_meta"]["source"], "profile")
        self.assertEqual(engine.state.data["state_meta"]["source"], "heartflow")
        self.assertEqual(engine.state.data["state_meta"]["provenance"]["joy"]["source"], "heartflow")

    def test_full_vectors_are_marked_initialized_only_when_complete(self):
        engine = StateEngine(AmoState(), clock=lambda: 1700000000.0)
        engine.emit("SOUL_PROFILE_CHANGED", values=dict(SOUL_DEFAULTS))
        engine.emit("STATE_VECTOR_CHANGED", values=dict(STATE_DEFAULTS))
        self.assertFalse(engine.state.data["soul_meta"]["initialized"])
        self.assertTrue(engine.state.data["state_meta"]["initialized"])
        evidence = {
            key: {"ref": "persona:" + key, "method": "explicit", "confidence": 0.95}
            for key in SOUL_DEFAULTS
        }
        engine.update_soul(dict(SOUL_DEFAULTS), source="persona", evidence=evidence)
        self.assertTrue(engine.state.data["soul_meta"]["initialized"])

    def test_mental_state_projects_only_explicit_dominant_emotion(self):
        vector = state_from_mental({
            "emotion": {"state": "低落", "intensity": 0.73},
            "inner": {
                "pleasure": 0.82, "security": 0.25,
                "affiliation": 0.72, "attachment": 0.68,
            },
            "axes": {"stress": 0.64},
            "physiology": {"energy": 0.31, "fatigue": 0.77},
        })
        self.assertEqual(vector["sadness"], 0.73)
        # 高愉悦/低安全/高压力本身不能推断喜悦、恐惧或愤怒。
        self.assertEqual(vector["joy"], 0.0)
        self.assertNotIn("fear", vector)
        self.assertEqual(vector["anger"], 0.0)
        self.assertEqual(vector["energy"], 0.31)
        self.assertEqual(vector["fatigue"], 0.77)
        self.assertEqual(vector["intimacy"], 0.72)
        self.assertNotIn("libido", vector)
        self.assertNotIn("reproduction", vector)

    def test_mental_state_maps_only_matching_emotion_labels(self):
        self.assertEqual(
            state_from_mental({"emotion": {"state": "愉悦", "intensity": 0.66}}),
            {"joy": 0.66, "sadness": 0.0, "anger": 0.0},
        )
        self.assertEqual(
            state_from_mental({"emotion": {"state": "烦躁", "intensity": 0.81}}),
            {"joy": 0.0, "sadness": 0.0, "anger": 0.81},
        )
        self.assertEqual(
            state_from_mental({"emotion": {"state": "紧张", "intensity": 0.70}}),
            {"joy": 0.0, "sadness": 0.0, "anger": 0.0},
        )
        # 无效强度不能污染向量。
        self.assertEqual(
            state_from_mental({"emotion": {"state": "低落", "intensity": float("nan")}}),
            {},
        )

    def test_mental_state_ignores_missing_or_invalid_axes(self):
        self.assertEqual(state_from_mental({}), {})
        vector = state_from_mental({
            "inner": {
                "pleasure": "unknown", "security": "unknown",
                "attachment": "unknown", "affiliation": True,
            },
            "axes": {"stress": float("nan")},
            "physiology": {"energy": True},
        })
        self.assertEqual(vector, {})

    def test_heartflow_declares_separate_human_drives(self):
        self.assertIn(Desire.LIBIDO, DIMENSIONS)
        self.assertIn(Desire.REPRODUCTION, DIMENSIONS)
        self.assertGreater(EVENT_DELTAS[HeartflowEvent.CHAT_TEASE][Desire.LIBIDO], 0)
        self.assertGreater(
            EVENT_DELTAS[HeartflowEvent.PHYSIOLOGY_HORMONAL_SHIFT][Desire.REPRODUCTION], 0
        )

    def test_heartflow_mapping_is_partial_when_new_drives_have_no_provenance(self):
        raw = {
            "joy": 70, "anger": 10, "sadness": 20, "fear": 5,
            "energy": 80, "desire_body": 40,
            "desire_libido": 30, "desire_reproduction": 15,
        }
        legacy_provided = {
            "joy", "anger", "sadness", "fear", "energy", "desire_body",
        }
        vector = state_from_heartflow(raw, provided=legacy_provided)
        self.assertEqual(set(vector), {
            "joy", "anger", "sadness", "fear", "energy", "fatigue", "intimacy",
        })
        self.assertNotIn("libido", vector)
        self.assertNotIn("reproduction", vector)

    def test_new_heartflow_install_has_explicit_baseline_dimensions(self):
        class EmptyKV:
            def kv_get(self, key, default=None):
                return default
            def kv_set(self, key, value):
                pass
        flow = Heartflow(EmptyKV())
        flow.load()
        self.assertIn("desire_libido", flow.provided_dimensions())
        self.assertIn("desire_reproduction", flow.provided_dimensions())

    def test_heartflow_old_database_does_not_claim_new_dimensions(self):
        class MemoryKV:
            def __init__(self):
                self.data = {"heartflow": {
                    dim.value: 30.0 for dim in DIMENSIONS
                    if dim not in (Desire.LIBIDO, Desire.REPRODUCTION)
                }}
            def kv_get(self, key, default=None):
                return self.data.get(key, default)
            def kv_set(self, key, value):
                self.data[key] = value

        db = MemoryKV()
        flow = Heartflow(db)
        flow.load()
        self.assertNotIn("desire_libido", flow.provided_dimensions())
        self.assertNotIn("desire_reproduction", flow.provided_dimensions())
        flow.apply(HeartflowEvent.CHAT_TEASE)
        self.assertIn("desire_libido", flow.provided_dimensions())
        self.assertNotIn("desire_reproduction", flow.provided_dimensions())
        flow.apply(HeartflowEvent.PHYSIOLOGY_HORMONAL_SHIFT)
        self.assertIn("desire_reproduction", flow.provided_dimensions())

    def test_legacy_heartflow_migrates_incrementally_into_canonical_state(self):
        class MemoryKV:
            def __init__(self):
                self.data = {"heartflow": {
                    dim.value: 30.0 for dim in DIMENSIONS
                    if dim not in (Desire.LIBIDO, Desire.REPRODUCTION)
                }}
            def kv_get(self, key, default=None):
                return self.data.get(key, default)
            def kv_set(self, key, value):
                self.data[key] = value

        flow = Heartflow(MemoryKV())
        engine = StateEngine(AmoState(), clock=lambda: 1700000000.0)
        flow.load()
        engine.update_state_vector(
            state_from_heartflow(flow.values(), provided=flow.provided_dimensions()),
            source="heartflow-migration",
        )
        self.assertFalse(engine.state.data["state_meta"]["initialized"])
        self.assertNotIn("libido", engine.state.data["state_meta"]["provided"])
        flow.apply(HeartflowEvent.CHAT_TEASE)
        flow.apply(HeartflowEvent.PHYSIOLOGY_HORMONAL_SHIFT)
        engine.update_state_vector(
            state_from_heartflow(flow.values(), provided=flow.provided_dimensions()),
            source="heartflow",
        )
        self.assertTrue(engine.state.data["state_meta"]["initialized"])
        self.assertIn("libido", engine.state.data["state_meta"]["provided"])
        self.assertIn("reproduction", engine.state.data["state_meta"]["provided"])
        self.assertEqual(engine.state.data["state_meta"]["provenance"]["libido"]["source"], "heartflow")
        self.assertEqual(engine.state.data["state_meta"]["provenance"]["reproduction"]["source"], "heartflow")

    def test_heartflow_mapping_requires_explicit_libido_and_reproduction(self):
        raw = {
            "joy": 70, "anger": 10, "sadness": 20, "fear": 5,
            "energy": 80, "desire_body": 40,
            "desire_libido": 30, "desire_reproduction": 15,
        }
        vector = state_from_heartflow(raw)
        self.assertEqual(vector["joy"], 0.7)
        self.assertEqual(vector["fatigue"], 0.2)
        self.assertEqual(vector["intimacy"], 0.4)
        self.assertEqual(vector["libido"], 0.3)
        self.assertEqual(vector["reproduction"], 0.15)
        self.assertEqual(state_from_heartflow({"joy": 70}, provided=()), {})

    def test_bad_numbers_do_not_corrupt_vector(self):
        vector = normalize_vector({
            "joy": float("nan"), "anger": float("inf"), "fear": True,
        }, STATE_DEFAULTS)
        self.assertEqual(vector["joy"], STATE_DEFAULTS["joy"])
        self.assertEqual(vector["anger"], STATE_DEFAULTS["anger"])
        self.assertEqual(vector["fear"], STATE_DEFAULTS["fear"])

    def test_invalid_soul_patch_preserves_last_verified_value(self):
        engine = StateEngine(AmoState(), clock=lambda: 1700000000.0)
        evidence = {"empathy": {
            "ref": "persona:empathy", "method": "explicit", "confidence": 0.91,
        }}
        engine.update_soul({"empathy": 0.84}, source="persona", evidence=evidence)
        engine.update_soul({"empathy": True}, source="broken_input", evidence=evidence)
        soul = engine.info()["soul"]
        self.assertEqual(soul["values"], {"empathy": 0.84})
        self.assertEqual(soul["coverage"], 1)
        self.assertEqual(
            soul["provenance"]["empathy"]["evidence_ref"], "persona:empathy"
        )

    def test_invalid_vector_values_never_gain_provenance_or_verification(self):
        engine = StateEngine(AmoState(), clock=lambda: 1700000000.0)
        engine.update_soul(
            {"morality": True},
            source="persona",
            evidence={"morality": {
                "ref": "persona:morality", "method": "explicit", "confidence": 0.99,
            }},
        )
        engine.update_state_vector({"fear": float("nan")}, source="mental_state")
        engine.update_state_vector({"energy": 0.88}, source="valid_source")
        engine.update_state_vector({"energy": float("nan")}, source="broken_source")
        soul = engine.info()["soul"]
        state = engine.info()["state_vector"]
        self.assertNotIn("morality", soul["provided"])
        self.assertNotIn("morality", soul["verified"])
        self.assertFalse(soul["has_data"])
        self.assertNotIn("fear", state["provenance"])
        self.assertEqual(state["values"]["energy"], 0.88)
        self.assertEqual(state["provenance"]["energy"]["source"], "valid_source")
        self.assertTrue(state["has_data"])

    def test_soul_radar_requires_traceable_evidence_per_dimension(self):
        engine = StateEngine(AmoState(), clock=lambda: 1700000000.0)
        engine.update_soul(
            {"empathy": 0.84},
            source="persona",
            evidence={"empathy": {
                "ref": "persona:empathy", "method": "explicit", "confidence": 0.91,
            }},
        )
        soul = engine.info()["soul"]
        self.assertTrue(soul["has_data"])
        self.assertFalse(soul["initialized"])
        self.assertEqual(soul["coverage"], 1)
        self.assertEqual(soul["values"], {"empathy": 0.84})
        self.assertEqual(
            soul["provenance"]["empathy"]["evidence_ref"], "persona:empathy"
        )
        # 未达到可信门槛的推断不能算入覆盖率。
        engine.update_soul(
            {"morality": 0.95},
            source="llm_inference",
            evidence={"morality": {
                "ref": "chat:123", "method": "derived", "confidence": 0.42,
            }},
        )
        soul = engine.info()["soul"]
        self.assertEqual(soul["coverage"], 1)
        self.assertNotIn("morality", soul["values"])

    def test_uninitialized_soul_radar_does_not_expose_placeholder_values(self):
        engine = StateEngine(AmoState(), clock=lambda: 1700000000.0)
        soul = engine.info()["soul"]
        self.assertFalse(soul["initialized"])
        self.assertFalse(soul["has_data"])
        self.assertEqual(soul["values"], {})
        self.assertEqual({item["value"] for item in soul["radar"]}, {0.0})

    def test_partial_state_vector_is_visible_without_faking_missing_axes(self):
        engine = StateEngine(AmoState(), clock=lambda: 1700000000.0)
        engine.update_state_vector({"joy": 0.73}, source="mental_state")
        snap = engine.info()
        state = snap["state_vector"]
        self.assertTrue(state["has_data"])
        self.assertFalse(state["initialized"])
        self.assertFalse(state["complete"])
        self.assertEqual(state["coverage"], 1)
        self.assertEqual(state["values"], {"joy": 0.73})
        radar = {item["key"]: item["value"] for item in state["radar"]}
        self.assertEqual(radar["joy"], 0.73)
        self.assertEqual(radar["fear"], 0.0)

    def test_legacy_initialized_flag_without_dimension_provenance_is_not_trusted(self):
        state = AmoState({
            "soul_meta": {"initialized": True},
            "state_meta": {"initialized": True},
        })
        snap = StateEngine(state, clock=lambda: 1700000000.0).info()
        self.assertFalse(snap["soul"]["initialized"])
        self.assertFalse(snap["soul"]["has_data"])
        self.assertFalse(snap["state_vector"]["initialized"])
        self.assertFalse(snap["state_vector"]["has_data"])
        self.assertEqual(snap["soul"]["values"], {})
        self.assertEqual(snap["state_vector"]["values"], {})

    def test_snapshot_exposes_two_radar_payloads(self):
        engine = StateEngine(AmoState(), clock=lambda: 1700000000.0)
        snap = engine.info()
        self.assertEqual(len(snap["soul"]["radar"]), 9)
        self.assertEqual(len(snap["state_vector"]["radar"]), 9)
        self.assertEqual(snap["state_vector"]["radar"][7]["key"], "libido")
        self.assertEqual(snap["soul"]["radar"][6]["key"], "morality")

    def test_old_state_loads_with_vector_defaults(self):
        state = AmoState({"world": {"place": "家"}})
        self.assertEqual(state.world["place"], "家")
        self.assertEqual(state.soul, SOUL_DEFAULTS)
        self.assertEqual(state.state_vector, STATE_DEFAULTS)
        self.assertFalse(state.data["soul_meta"]["initialized"])
        self.assertFalse(state.data["state_meta"]["initialized"])


if __name__ == "__main__":
    unittest.main()
