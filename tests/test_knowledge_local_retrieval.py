# -*- coding: utf-8 -*-
"""本地 AKC 检索运行时测试；不依赖 AstrBot，也不调用任何模型。"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from amo_core.knowledge import KnowledgeEntry
from amo_core.knowledge_bridge import KnowledgeBridge


class FakePlugin:
    def cfg_bool(self, key, default=None):
        return default


class LocalKnowledgeRuntimeTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="amo-akc-local-recall-")
        self.addCleanup(shutil.rmtree, self.root, True)
        self.bridge = KnowledgeBridge(FakePlugin(), base_dir=self.root)
        self.addCleanup(self.bridge.close)

    def test_group_retrieval_reads_global_and_current_group_but_not_private(self):
        self.bridge.retrieve("重庆地理", scope="group", group_id="g1")
        service = self.bridge._service
        global_row = service.add(KnowledgeEntry(
            "重庆地理位于中国西南部，长江和嘉陵江在主城区交汇。",
            category="world", status="active", scope_type="global",
        ))
        group_row = service.add(KnowledgeEntry(
            "重庆地理群聊资料：本群正在讨论重庆地理。",
            category="world", status="active", scope_type="group", scope_id="g1",
        ))
        private_row = service.add(KnowledgeEntry(
            "重庆地理私聊资料：这条只属于用户 u1。",
            category="world", status="active", scope_type="private", scope_id="u1",
        ))
        result = self.bridge.retrieve(
            "重庆地理", uid="u1", scope="group", group_id="g1",
            limit=6, budget_chars=1600,
        )
        ids = {item["id"] for item in result["items"]}
        self.assertIn(global_row["id"], ids)
        self.assertIn(group_row["id"], ids)
        self.assertNotIn(private_row["id"], ids)
        self.assertEqual(result["retrieval_backend"], "LOCAL_SQLITE_FTS5_TRIGRAM")
        self.assertEqual(result["llm_calls"], 0)
        self.assertEqual(result["remote_calls"], 0)

    def test_private_retrieval_reads_only_current_users_private_scope(self):
        self.bridge.retrieve("家庭常识", uid="u1", scope="private")
        service = self.bridge._service
        own = service.add(KnowledgeEntry(
            "家庭常识 u1 专属资料，只有当前用户可以看到。",
            category="general", status="active", scope_type="private", scope_id="u1",
        ))
        other = service.add(KnowledgeEntry(
            "家庭常识 u2 专属资料，不能被 u1 看到。",
            category="general", status="active", scope_type="private", scope_id="u2",
        ))
        result = self.bridge.retrieve("家庭常识", uid="u1", scope="private", limit=6)
        ids = {item["id"] for item in result["items"]}
        self.assertIn(own["id"], ids)
        self.assertNotIn(other["id"], ids)

    def test_local_miss_returns_offline_source_routes_without_remote_fetch(self):
        result = self.bridge.retrieve("中国历史朝代", uid="u1", scope="private")
        self.assertEqual(result["items"], [])
        self.assertIn("cn_history", {item["id"] for item in result["acquisition_routes"]})
        self.assertIn("中国国家图书馆", result["text"])
        self.assertIn("不是已核实的答案证据", result["text"])
        self.assertEqual(result["llm_calls"], 0)
        self.assertEqual(result["remote_calls"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
