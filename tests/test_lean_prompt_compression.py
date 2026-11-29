# -*- coding: utf-8 -*-
"""Lean prompt compression must retain the high-value semantic guardrails."""

from __future__ import annotations

import ast
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_lean_parts():
    with open(os.path.join(ROOT, "main.py"), encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "HumanCorePlugin":
            for item in node.body:
                if isinstance(item, ast.Assign):
                    if any(isinstance(t, ast.Name) and t.id == "LEAN_PARTS" for t in item.targets):
                        return ast.literal_eval(item.value)
    raise AssertionError("HumanCorePlugin.LEAN_PARTS not found")


LEAN_PARTS = load_lean_parts()


def load_lean_renderer():
    with open(os.path.join(ROOT, "amo_core", "misc.py"), encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "MiscMixin":
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == "_lean_parts":
                    module = ast.Module(body=[item], type_ignores=[])
                    namespace = {}
                    exec(compile(ast.fix_missing_locations(module), "amo_core/misc.py", "exec"), namespace)
                    return namespace["_lean_parts"]
    raise AssertionError("MiscMixin._lean_parts not found")


LEAN_RENDERER = load_lean_renderer()


class LeanPromptCompressionTest(unittest.TestCase):
    def test_important_rules_have_compact_replacements(self):
        required = (
            "【人称】", "【先辨三件事】", "【身体和情绪是你的】",
            "【后台不外泄】", "【怎么说】", "【怎么叫他】",
            "【一句话一个主语】", "【他随口提的东西】",
            "【气质基线】", "【他打字的样子】",
            "【是不是在问你】", "【谁是「我」】",
        )
        for tag in required:
            self.assertTrue(LEAN_PARTS.get(tag), "missing lean replacement: " + tag)

    def test_replacements_preserve_identity_and_attribution(self):
        combined = "\n".join(LEAN_PARTS.values())
        for phrase in ("沈晓沫本人", "当前说话人", "他的经历归他",
                       "身体归属", "模型、厂商、插件", "阿墨", "老公"):
            self.assertIn(phrase, combined)

    def test_lean_renderer_replaces_long_rules(self):
        class Fake:
            LEAN_PARTS = LEAN_PARTS

            @staticmethod
            def cfg_str(_key, default=""):
                return "lean"

        source = ["【人称】" + "原始长规则", "【气质基线】" + "原始长规则"]
        result = LEAN_RENDERER(Fake(), source)
        self.assertEqual(len(result), 2)
        self.assertIn("当前说话人", result[0])
        self.assertIn("直快爽利", result[1])
        self.assertNotIn("原始长规则", "\n".join(result))


if __name__ == "__main__":
    unittest.main(verbosity=2)
