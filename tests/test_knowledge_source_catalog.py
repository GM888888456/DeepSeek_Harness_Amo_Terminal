# -*- coding: utf-8 -*-
"""离线资料获取目录：只匹配本地规则，不联网。"""

from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from amo_core.knowledge.source_catalog import find_source_routes, render_source_routes


class SourceCatalogTest(unittest.TestCase):
    def test_history_geography_curriculum_and_life_have_local_routes(self):
        expected = {
            "中国历史朝代": "cn_history",
            "世界历史": "world_history",
            "重庆地理": "geography",
            "高中物理教科书": "cn_curriculum",
            "日本学校课程": "jp_curriculum",
            "牛肉食品安全保存": "life_safety",
            "生活小常识": "everyday_life",
            "Python数据库": "computing",
        }
        for query, route_id in expected.items():
            with self.subTest(query=query):
                routes = find_source_routes(query)
                self.assertIn(route_id, {route["id"] for route in routes})

    def test_routes_are_source_discovery_guidance_not_factual_evidence(self):
        text = render_source_routes("中国历史")
        self.assertIn("不是已核实的答案证据", text)
        self.assertIn("中国国家图书馆", text)
        self.assertIn("下载资料", text)
        self.assertIn("不得声称已经查证", text)

    def test_unknown_topic_does_not_invent_a_source(self):
        self.assertEqual(find_source_routes("完全未知的随机词"), [])
        self.assertEqual(render_source_routes("完全未知的随机词"), "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
