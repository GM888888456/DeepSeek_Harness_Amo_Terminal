# -*- coding: utf-8 -*-
"""开车口径 + 点名艾特 + 群里的鱼名单（2026-12-01 用户报的两个问题）。

1) 日程写着老周开车，她却说「我在开车」——出口要改口，状态里要写清谁开车；
2) 问她群里有几个低等鱼，她凭印象报两个——名单要真的给出来，点名要真艾特。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from amo_core.bots import rule_line  # noqa: E402
from amo_core.misc import MiscMixin  # noqa: E402


class Store:
    def __init__(self):
        self.data = {}

    def kv_get(self, key, default=None):
        return self.data.get(key, default)

    def kv_set(self, key, value):
        self.data[key] = value


class Guard(MiscMixin):
    """只借 MiscMixin 的两个方法，不跑 __init__。"""

    def _short_place(self, place):
        return str(place or "")


def test_drive_claim_is_rewritten_to_laozhou():
    guard = Guard()
    for text in ("我在开车呢，回头再看", "我正开车", "我亲自开", "我开车呢"):
        fixed = guard._guard_self_location(text, "路上")
        assert "老周" in fixed, text
        assert "我开车" not in fixed


def test_open_window_is_not_a_car():
    guard = Guard()
    assert guard._guard_self_location("我开车窗透透气", "路上") == "我开车窗透透气"


def test_rule_line_lists_confirmed_and_pending():
    store = Store()
    store.kv_set("bot_blacklist", {"2864250550": {"name": "追的笨小鱼"}})
    store.kv_set("bot_classifications", {
        "111": {"status": "collecting"},
        "222": {"status": "human"},
        "333": {"status": "unknown"},
    })
    line = rule_line(store)
    assert "追的笨小鱼" in line and "2864250550" in line
    assert "饭饭鲸" in line
    assert "另有 2 个号" in line      # human 那条不算「没判出来」
    assert "低等鱼" in line
    assert "@" in line                 # 点名要真艾特


def test_rule_line_skips_human_records():
    store = Store()
    store.kv_set("known_bots", {"999": {"name": "真人甲", "type": "human"}})
    assert "真人甲" not in rule_line(store)


def test_at_names_become_real_at_segments():
    guard = Guard()
    chain = guard._chain_from_text(None, "@追 你也是鱼", {"追": "2406413593"})
    kinds = [type(comp).__name__ for comp in chain]
    assert "At" in kinds
    at = [comp for comp in chain if type(comp).__name__ == "At"][0]
    assert str(at.qq) == "2406413593"
    assert any(type(comp).__name__ == "Plain" and "你也是鱼" in comp.text
               for comp in chain)


def test_at_uid_markup():
    guard = Guard()
    chain = guard._chain_from_text(None, "看[At:123456789]这个", {})
    at = [comp for comp in chain if type(comp).__name__ == "At"][0]
    assert str(at.qq) == "123456789"


def test_unknown_name_keeps_at_text():
    guard = Guard()
    chain = guard._chain_from_text(None, "@查无此人 嗯", {})
    assert chain[0].text.startswith("@查无此人")
    assert not any(type(comp).__name__ == "At" for comp in chain)
