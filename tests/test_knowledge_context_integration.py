# -*- coding: utf-8 -*-
"""本地 AKC 检索接入聊天上下文的契约测试。"""

from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from amo_core.context import ContextMixin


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
                self.assertTrue(ContextMixin._knowledge_query_worthy(query))

    def test_personal_memory_questions_do_not_use_world_knowledge(self):
        for query in (
            "你记得我昨天说什么吗？",
            "我之前告诉过你什么？",
            "我们上次聊到哪里了？",
        ):
            with self.subTest(query=query):
                self.assertFalse(ContextMixin._knowledge_query_worthy(query))

    def test_short_chitchat_does_not_trigger_knowledge_retrieval(self):
        for query in ("嗯", "哈哈", "晚安", "吃饭了吗"):
            with self.subTest(query=query):
                self.assertFalse(ContextMixin._knowledge_query_worthy(query))


if __name__ == "__main__":
    unittest.main(verbosity=2)
