# -*- coding: utf-8 -*-
import unittest

from schedule_policy import (
    apply_routine_timing,
    normalize_routine,
    social_evening_today,
)


class SchedulePolicyTests(unittest.TestCase):
    def test_routine_values_are_bounded_and_normalized(self):
        routine = normalize_routine({
            "day_shift_range_min": [120, -120],
            "social_probability": 4,
            "social_days": [0, 2, 7, "4", "bad"],
        })
        self.assertEqual(routine["day_shift_range_min"], [-90, 90])
        self.assertEqual(routine["social_probability"], 1.0)
        self.assertEqual(routine["social_days"], [0, 2, 4])
        invalid = normalize_routine({
            "adaptive_timing": "false",
            "day_shift_range_min": "20",
            "social_probability": float("nan"),
        })
        self.assertFalse(invalid["adaptive_timing"])
        self.assertEqual(invalid["day_shift_range_min"], [-20, 30])
        self.assertEqual(invalid["social_probability"], 0.28)

    def test_daily_timing_is_deterministic_and_keeps_day_boundaries(self):
        segments = [
            {"start": "00:00", "end": "06:40", "activity": "睡眠"},
            {"start": "06:40", "end": "07:20", "activity": "起床"},
            {"start": "07:20", "end": "08:00", "activity": "早餐"},
            {"start": "23:00", "end": "24:00", "activity": "睡眠"},
        ]
        ctx = {
            "day": "2026-12-05",
            "seed": 872341,
            "profile": {"routine": {"day_shift_range_min": [17, 17]}},
        }
        first = apply_routine_timing(segments, ctx)
        second = apply_routine_timing(segments, ctx)
        self.assertEqual(first, second)
        self.assertEqual(first[0]["start"], "00:00")
        self.assertEqual(first[-1]["end"], "24:00")
        self.assertEqual(segments[1]["start"], "06:40")
        self.assertNotEqual(first[1]["start"], segments[1]["start"])

    def test_timing_shift_never_creates_zero_length_segment(self):
        segments = [{"start": "23:45", "end": "24:00", "activity": "睡眠"}]
        ctx = {
            "day": "2026-12-05",
            "seed": 1,
            "profile": {"routine": {"day_shift_range_min": [30, 30]}},
        }
        shifted = apply_routine_timing(segments, ctx)
        self.assertEqual(shifted[0]["start"], "23:45")
        self.assertEqual(shifted[0]["end"], "24:00")

    def test_social_policy_uses_explicit_days_or_seeded_probability(self):
        monday = {"day": "2026-12-07", "seed": 11, "profile": {"routine": {"social_days": [0]}}}
        self.assertTrue(social_evening_today(monday))
        self.assertFalse(social_evening_today({
            "day": "2026-12-08", "seed": 11,
            "profile": {"routine": {"social_days": [0]}},
        }))
        always = {"day": "2026-12-05", "seed": 1, "profile": {"routine": {"social_probability": 1}}}
        never = {"day": "2026-12-05", "seed": 1, "profile": {"routine": {"social_probability": 0}}}
        self.assertTrue(social_evening_today(always))
        self.assertFalse(social_evening_today(never))


if __name__ == "__main__":
    unittest.main()
