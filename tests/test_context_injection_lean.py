# -*- coding: utf-8 -*-
"""闲聊不注入经营快照的回归测试。"""

from __future__ import annotations

import ast
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_method(source_path, class_name, method_name):
    with open(os.path.join(ROOT, source_path), encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == method_name:
                    module = ast.Module(body=[item], type_ignores=[])
                    namespace = {}
                    exec(compile(ast.fix_missing_locations(module), source_path, "exec"), namespace)
                    return namespace[method_name]
    raise AssertionError("%s.%s not found" % (class_name, method_name))


DESK_LINE = load_method("amo_core/context.py", "ContextMixin", "_desk_line")


class FakeEvent:
    def __init__(self, message, private=True):
        self.message_str = message
        self.private = private

    def is_private_chat(self):
        return self.private


class DeskContextLeanTest(unittest.TestCase):
    def test_private_chitchat_does_not_load_business_snapshot(self):
        # 过去私聊每轮都会读取并注入公司、财务快照。
        self.assertEqual(DESK_LINE(object(), FakeEvent("在吗")), "")
        self.assertEqual(ContextMixin._desk_line(object(), FakeEvent("哈哈哈哈")), "")

    def test_group_chitchat_does_not_load_business_snapshot(self):
        self.assertEqual(ContextMixin._desk_line(object(), FakeEvent("早上好", private=False)), "")

    def test_business_topic_still_enters_snapshot_path(self):
        # 相关话题仍保留原有快照能力；在没有部署数据目录时安全返回空。
        result = ContextMixin._desk_line(object(), FakeEvent("公司今天有什么待批文件"))
        self.assertIsInstance(result, str)


if __name__ == "__main__":
    unittest.main(verbosity=2)
