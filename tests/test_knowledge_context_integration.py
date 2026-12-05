# -*- coding: utf-8 -*-
"""本地 AKC 检索接入聊天上下文的契约测试。"""

from __future__ import annotations

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from amo_core.knowledge.query_gate import knowledge_query_worthy


class KnowledgeQueryGateTest(unittest.TestCase):
    def test_educational_and_everyday_questions_use_local_knowledge(self):
        for query in (
            "重庆的地理和历史是什么？",
            "牛肉应该怎么保存？",
            "为什么天空是蓝色的？",
            "急救的基本常识有哪些",
            "数学里的二次函数是什么",
        ):
            with self.subTest(query=query):
                self.assertTrue(knowledge_query_worthy(query))

    def test_personal_memory_questions_do_not_use_world_knowledge(self):
        for query in (
            "你记得我昨天说什么吗？",
            "我之前告诉过你什么？",
            "我们上次聊到哪里了？",
        ):
            with self.subTest(query=query):
                self.assertFalse(knowledge_query_worthy(query))

    def test_short_chitchat_does_not_trigger_knowledge_retrieval(self):
        for query in ("嗯", "哈哈", "晚安", "吃饭了吗", "你怎么样？"):
            with self.subTest(query=query):
                self.assertFalse(knowledge_query_worthy(query))

    def test_context_calls_local_bridge_off_event_loop_and_injects_separate_layer(self):
        context_path = os.path.join(ROOT, "amo_core", "context.py")
        with open(context_path, "r", encoding="utf-8") as handle:
            source = handle.read()
        self.assertIn("retrieve_knowledge", source)
        self.assertIn("asyncio.to_thread", source)
        self.assertIn('parts.append("【知识资料】', source)
        self.assertIn('"knowledge"', source)

    def test_local_retrieval_configuration_defaults_on_with_small_budget(self):
        schema_path = os.path.join(ROOT, "_conf_schema.json")
        with open(schema_path, "r", encoding="utf-8") as handle:
            schema = json.load(handle)
        self.assertTrue(schema["enable_knowledge_recall"]["default"])
        self.assertEqual(schema["knowledge_recall_limit"]["default"], 3)
        self.assertEqual(schema["knowledge_recall_budget_chars"]["default"], 1200)


if __name__ == "__main__":
    unittest.main(verbosity=2)
