# -*- coding: utf-8 -*-
"""投资信息按需展开：闲聊保留短摘要，投资话题保留完整明细。"""

from __future__ import annotations

import ast
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_invest_method():
    path = os.path.join(ROOT, "amo_core", "economy.py")
    with open(path, encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "EconomyMixin":
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == "_invest_line":
                    module = ast.Module(body=[item], type_ignores=[])
                    namespace = {}
                    exec(compile(ast.fix_missing_locations(module), path, "exec"), namespace)
                    return namespace["_invest_line"]
    raise AssertionError("EconomyMixin._invest_line not found")


INVEST_LINE = load_invest_method()


class FakeState:
    def __init__(self, invest):
        self.invest = invest


class FakePlugin:
    def __init__(self, invest):
        self.state = FakeState(invest)


class InvestmentPromptTest(unittest.TestCase):
    def test_no_position_summary_does_not_inject_buy_advice(self):
        result = INVEST_LINE(FakePlugin({}), detailed=False)
        self.assertIn("当前没有股票持仓", result)
        self.assertNotIn("闲钱可以买", result)

    def test_compact_summary_keeps_awareness_but_limits_detail(self):
        invest = {
            "positions": [
                {"name": "AAA", "qty": 100, "pnl_pct": 2.5, "last": 10},
                {"name": "BBB", "qty": 200, "pnl_pct": -1.0, "last": 20},
                {"name": "CCC", "qty": 300, "pnl_pct": 3.0, "last": 30},
            ],
            "day_pnl": 120,
            "leverage": 2,
            "aggressive": True,
            "futures": {"positions": [{"name": "IF"}]},
        }
        result = INVEST_LINE(FakePlugin(invest), detailed=False)
        self.assertIn("持仓3只", result)
        self.assertIn("AAA 100股(+2.5%)", result)
        self.assertIn("BBB 200股(-1.0%)", result)
        self.assertNotIn("CCC", result)
        self.assertIn("杠杆2倍", result)
        self.assertIn("期货仓位1笔", result)
        self.assertNotIn("现价", result)

    def test_detailed_mode_keeps_full_position_data(self):
        invest = {"positions": [{"name": "AAA", "qty": 100, "pnl_pct": 2.5, "last": 10}]}
        result = INVEST_LINE(FakePlugin(invest), detailed=True)
        self.assertIn("AAA 100股", result)
        self.assertIn("现价 10.00", result)


if __name__ == "__main__":
    unittest.main(verbosity=2)
