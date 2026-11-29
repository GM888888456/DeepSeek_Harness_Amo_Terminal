# -*- coding: utf-8 -*-
"""Heartflow 2.0 public facade. Legacy emotion dimensions are no longer stored."""
try:
    from .amo_core.emotion_engine import Heartflow, HeartflowEvent
except Exception:
    from amo_core.emotion_engine import Heartflow, HeartflowEvent

__all__ = ["Heartflow", "HeartflowEvent"]
