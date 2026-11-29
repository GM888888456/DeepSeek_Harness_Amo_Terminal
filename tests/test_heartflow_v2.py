# -*- coding: utf-8 -*-
import unittest

from amo_core.emotion_engine import Heartflow


class MemoryDB:
    def __init__(self, values=None):
        self.values = dict(values or {})

    def kv_get(self, key, default=None):
        return self.values.get(key, default)

    def kv_set(self, key, value):
        self.values[key] = value


class HeartflowV2Tests(unittest.TestCase):
    def test_fresh_state_uses_four_axes_and_no_legacy_dimensions(self):
        db = MemoryDB()
        engine = Heartflow(db)
        snap = engine.snapshot()
        self.assertEqual(snap["version"], 2)
        self.assertEqual(set(snap["axes"]), {"valence", "arousal", "agency", "affinity"})
        self.assertIn("needs", snap)
        self.assertNotIn("joy", snap)
        self.assertNotIn("desire_eye", snap)
        self.assertIn("heartflow_v2", db.values)

    def test_legacy_state_is_migrated_once_without_becoming_canonical(self):
        db = MemoryDB({"heartflow": {
            "base": 30, "joy": 70, "anger": 55, "desire_body": 60,
            "hunger": 45, "energy": 38,
        }})
        engine = Heartflow(db)
        snap = engine.snapshot()
        self.assertGreater(snap["emotions"]["joy"]["intensity"], 0)
        self.assertGreater(snap["emotions"]["anger"]["intensity"], 0)
        self.assertGreater(snap["needs"]["closeness"], 0)
        self.assertEqual(snap["body"]["energy"], 38)
        self.assertIn("heartflow", db.values)  # preserved as migration source
        self.assertIn("heartflow_v2", db.values)

    def test_event_updates_emotions_axes_and_needs(self):
        engine = Heartflow(MemoryDB())
        before = engine.snapshot()
        after = engine.apply("chat_ignored", relation_weight=1.8)
        self.assertGreater(after["emotions"]["loneliness"]["intensity"], 0)
        self.assertGreater(after["needs"]["companionship"], before["needs"]["companionship"])
        self.assertLess(after["axes"]["valence"], before["axes"]["valence"])

    def test_decay_reduces_transient_emotion_but_keeps_separate_need_state(self):
        engine = Heartflow(MemoryDB())
        engine.apply("chat_ignored")
        before = engine.snapshot()
        after = engine.decay(60)
        self.assertLess(after["emotions"]["loneliness"]["intensity"],
                        before["emotions"]["loneliness"]["intensity"])
        self.assertGreater(after["needs"]["companionship"], 0)

    def test_negative_legacy_bump_relieves_emotion(self):
        engine = Heartflow(MemoryDB())
        engine.bump({"anger": 8})
        before = engine.snapshot()["emotions"]["anger"]["intensity"]
        engine.bump({"anger": -3})
        after = engine.snapshot()["emotions"]["anger"]["intensity"]
        self.assertLess(after, before)

    def test_sleep_restores_energy_without_erasing_affinity(self):
        engine = Heartflow(MemoryDB())
        engine.bump({"affinity": 10})
        before = engine.snapshot()
        after = engine.decay(60, sleeping=True)
        self.assertGreater(after["body"]["energy"], before["body"]["energy"])
        self.assertGreater(after["axes"]["affinity"], 0)


if __name__ == "__main__":
    unittest.main()
