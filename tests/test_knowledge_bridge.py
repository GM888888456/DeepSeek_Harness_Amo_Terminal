# -*- coding: utf-8 -*-
"""Shared PostgreSQL knowledge bridge tests; no local SQLite fixtures."""

from __future__ import annotations

import os
import queue
import unittest
from unittest import mock

from amo_core import knowledge_bridge as kb
from amo_core.memory_ops import MemoryOpsMixin

WAL = "SQLite WAL 模式通过预写日志保证事务提交的原子性和并发读取。"
PERSON = "他今天去公司加班了，晚上十点才回家。"


class FakePlugin:
    def cfg_bool(self, key, default=None):
        return True if default is None else default


class FakeLink:
    def __init__(self, available=True):
        self.is_available = available
        self.writes = []

    def available(self):
        return self.is_available

    def remember(self, content, **kwargs):
        self.writes.append((content, kwargs))
        return {"ok": True, "status": "added", "id": "memory-1"}

    def search(self, query, **kwargs):
        return {"ok": True, "items": [], "text": "SQLite WAL knowledge"}


class BridgeCase(unittest.TestCase):
    def setUp(self):
        kb.reset()
        self.addCleanup(kb.reset)

    def bridge(self, plugin=None, **kwargs):
        kwargs.setdefault("link", FakeLink())
        kwargs.setdefault("enabled", True)
        return kb.configure(plugin=plugin or FakePlugin(), **kwargs)


class SwitchTest(BridgeCase):
    def test_missing_shared_sdk_fails_closed(self):
        bridge = kb.configure(plugin=FakePlugin(), enabled=True, link=None)
        self.assertFalse(bridge.enabled())
        self.assertFalse(bridge.observe({"content": WAL}))

    def test_explicit_disable_stops_writes(self):
        bridge = self.bridge(enabled=False)
        self.assertFalse(bridge.enabled())
        self.assertFalse(bridge.observe({"content": WAL}))


class LearningTest(BridgeCase):
    def test_learns_reusable_knowledge_through_shared_api(self):
        link = FakeLink()
        bridge = self.bridge(link=link)
        self.assertTrue(bridge.observe({
            "content": WAL, "kind": "fact", "uid": "u1",
            "scope": "private", "origin_id": "message-1",
        }))
        self.assertTrue(bridge.flush(2.0))
        self.assertEqual(bridge.counters["added"], 1)
        self.assertEqual(len(link.writes), 1)
        self.assertEqual(link.writes[0][1]["category"], "OTHER")

    def test_group_scope_is_rejected_until_group_entity_exists(self):
        link = FakeLink()
        bridge = self.bridge(link=link)
        self.assertFalse(bridge.observe({
            "content": WAL, "uid": "u1", "scope": "group", "group_id": "g9",
        }))
        self.assertEqual(link.writes, [])
        self.assertEqual(bridge.counters["skipped"], 1)

    def test_person_fact_is_dropped_by_rules(self):
        link = FakeLink()
        bridge = self.bridge(link=link)
        self.assertTrue(bridge.observe({"content": PERSON, "uid": "u1", "scope": "private"}))
        self.assertTrue(bridge.flush(2.0))
        self.assertEqual(bridge.counters["skipped"], 1)
        self.assertEqual(link.writes, [])

    def test_batch_overflow_is_reported_not_fatal(self):
        bridge = self.bridge()
        bridge._queue = queue.Queue(maxsize=1)
        bridge._queue.put({"content": "占位", "uid": "u1"})
        with mock.patch.object(bridge, "_ensure_worker", return_value=None):
            self.assertFalse(bridge.observe({"content": WAL}))
        self.assertEqual(bridge.counters["dropped"], 1)


class HookTest(BridgeCase):
    def test_observe_memory_never_raises_when_sdk_is_missing(self):
        kb.configure(plugin=FakePlugin(), enabled=True, link=None)
        self.assertFalse(kb.observe_memory(object(), {"content": WAL}))

    def test_memory_ops_hook_is_silent_when_sdk_is_missing(self):
        kb.configure(plugin=FakePlugin(), enabled=True, link=None)
        MemoryOpsMixin._knowledge_observe(object(), "u1", WAL)

    def test_hook_enqueues_when_shared_link_is_configured(self):
        link = FakeLink()
        kb.configure(plugin=FakePlugin(), enabled=True, link=link)
        MemoryOpsMixin._knowledge_observe(FakePlugin(), "u1", WAL)
        self.assertTrue(kb.flush(2.0))
        self.assertEqual(len(link.writes), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
