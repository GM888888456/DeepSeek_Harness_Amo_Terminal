# -*- coding: utf-8 -*-
"""夸/凶/关心要真的进心相（2026-12-01 用户口径：夸了半天心相不动）。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from amo_core import human_state as HS  # noqa: E402


class Stub(HS.HumanState):
    def __init__(self):
        pass


def test_praise_is_an_event():
    stub = Stub()
    assert stub.affect_event("你真好看") == "被夸"
    assert stub.affect_event("怎么这么可爱啊") == "被夸"
    assert stub.affect_event("我越来越喜欢你了") == "被夸"


def test_negated_praise_is_not_an_event():
    stub = Stub()
    assert stub.affect_event("你不可爱") == ""
    assert stub.affect_event("今天没什么好说的") == ""


def test_scold_and_care_and_clingy():
    stub = Stub()
    assert stub.affect_event("滚") == "被凶"
    assert stub.affect_event("你有病吧") == "被凶"
    assert stub.affect_event("吃饭了吗") == "被关心"
    assert stub.affect_event("早点睡别熬夜") == "被关心"
    assert stub.affect_event("抱抱") == "撒娇"
    assert stub.affect_event("想你") == "撒娇"


def test_plain_chat_is_none():
    stub = Stub()
    assert stub.affect_event("今天天气还行") == ""
