# -*- coding: utf-8 -*-
"""别的机器人识别（2026-12-01）。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from amo_core.bots import (BOT_IDS, is_bot, looks_like_bot_message,  # noqa: E402
                           looks_like_bot_text, remember, tag, rule_line)


class Store:
    def __init__(self):
        self.data = {}

    def kv_get(self, key, default=None):
        return self.data.get(key, default)

    def kv_set(self, key, value):
        self.data[key] = value


def test_known_bot_by_uid():
    # 饭饭鲸的 QQ 昵称被学脏了，uid 才是唯一可靠的那条
    assert is_bot("2799924722", "来张自拍；对象呢")


def test_third_party_bot_by_name():
    assert is_bot("", "饭饭鲸-Agent")
    assert is_bot("", "前端家的Bot")
    assert is_bot("", "小冰")
    assert is_bot("", "DeepSeek 助手")


def test_third_party_bot_by_self_intro():
    assert looks_like_bot_text("作为一个AI助手，我不能回答这个")
    assert looks_like_bot_text("我是机器人哦")
    assert is_bot("999", "路人甲", text="我是人工智能")


def test_human_is_not_bot():
    assert not is_bot("3261748099", "墨辞烟")
    assert not is_bot("2406413593", "追")
    assert not looks_like_bot_text("我是你对象啊")


def test_card_component_means_bot():
    class Seg:
        def __init__(self, t):
            self.type = t

    assert looks_like_bot_message([Seg("Plain"), Seg("json")])
    assert not looks_like_bot_message([Seg("Plain"), Seg("Image")])


def test_remember_adds_to_kv():
    store = Store()
    assert remember(store, "123456", "某只鱼", why="自称")
    assert "123456" in store.kv_get("known_bots")
    assert is_bot("123456", "名字早改了", extra=store.kv_get("known_bots"))
    assert not remember(store, "123456", "某只鱼")   # 记过就不重复写


def test_tag_marks_bot():
    assert "别的机器人" in tag("饭饭鲸", "2799924722")
    assert tag("追", "2406413593") == "追"


def test_rule_line_has_the_line():
    assert "低等鱼" in rule_line()
    for uid in BOT_IDS:
        assert uid in rule_line()
