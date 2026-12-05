# -*- coding: utf-8 -*-
"""The generated knowledge shim must depend only on the installed HTTP SDK."""

from __future__ import annotations

import importlib.util
import os
import sys
import types
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class KnowledgeShimTest(TestCase):
    def test_missing_sdk_fails_closed_without_local_sqlite_fallback(self):
        with patch.dict(sys.modules, {"amo_data_client": None, "amo_data_client.compat": None}):
            module = load_module(ROOT / "amo_shared" / "knowledge_link.py", "knowledge_link_no_sdk")
        self.assertEqual(module.SHIM_SOURCE, "fallback")
        self.assertFalse(module.available())
        result = module.remember("A sufficiently long knowledge statement")
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "fallback")

    def test_shared_shim_forwards_to_installed_compat_sdk(self):
        fake_package = types.ModuleType("amo_data_client")
        fake_compat = types.ModuleType("amo_data_client.compat")

        class FakeKnowledgeLink:
            pass

        def fake_get_link(*args, **kwargs):
            return "shared-link"

        fake_compat.SHIM_VERSION = 2
        fake_compat.KnowledgeLink = FakeKnowledgeLink
        fake_compat.available = lambda *a, **k: True
        fake_compat.counters = lambda: {"calls": 1}
        fake_compat.get_link = fake_get_link
        fake_compat.remember = lambda text, **kwargs: {"ok": True, "status": "added"}
        fake_compat.search = lambda query, **kwargs: {"ok": True, "items": [], "text": ""}
        fake_compat.stats = lambda *a, **k: {"ok": True}
        fake_package.compat = fake_compat

        with patch.dict(sys.modules, {
            "amo_data_client": fake_package,
            "amo_data_client.compat": fake_compat,
        }):
            module = load_module(ROOT / "amo_shared" / "knowledge_link.py", "knowledge_link_with_sdk")
            self.assertEqual(module.SHIM_SOURCE, "akc_http")
            self.assertIs(module.KnowledgeLink, FakeKnowledgeLink)
            self.assertEqual(module.get_link(), "shared-link")
            self.assertTrue(module.available())
            self.assertTrue(module.remember("x")["ok"])

    def test_generated_plugin_entrypoint_is_also_filesystem_independent(self):
        module = load_module(ROOT / "knowledge_link.py", "generated_knowledge_link")
        self.assertIn(module.SHIM_SOURCE, {"fallback", "akc_http"})
        source = (ROOT / "knowledge_link.py").read_text(encoding="utf-8")
        self.assertNotIn("sys.path", source)
        self.assertNotIn("amo_core.knowledge", source)
        self.assertNotIn("sqlite3", source)

    def test_generator_uses_current_relationship_module_name(self):
        source = (ROOT / "tools" / "gen_knowledge_link.py").read_text(encoding="utf-8")
        self.assertIn("DeepSeek_Harness_Amo_Relationship", source)
        self.assertNotIn("DeepSeek_Harness_Amo_Image", source)


if __name__ == "__main__":
    import unittest
    unittest.main(verbosity=2)
