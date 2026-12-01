# -*- coding: utf-8 -*-
"""别的机器人识别（2026-12-01）。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from amo_core.bots import BOT_IDS, is_bot, tag, rule_line  # noqa: E402


def test_known_bot_by_uid():
    # 饭饭鲸的 QQ 昵称被学脏了，uid 才是唯一可靠的那条
    assert is_bot("2799924722", "来张自拍；对象呢")


def test_bot_by_name_hint():
    assert is_bot("", "饭饭鲸-Agent")
    assert is_bot("", "某人的Bot")


def test_human_is_not_bot():
    assert not is_bot("3261748099", "墨辞烟")
    assert not is_bot("2406413593", "追")


def test_tag_marks_bot():
    assert "别的机器人" in tag("饭饭鲸", "2799924722")
    assert tag("追", "2406413593") == "追"


def test_rule_line_has_the_line():
    assert "低等鱼" in rule_line()
    for uid in BOT_IDS:
        assert uid in rule_line()
