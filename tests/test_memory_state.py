# -*- coding: utf-8 -*-
"""Memory State Updater 测试（2026-12-01）。

核心回归：他说过「准备去面试」，后来说「已经进公司了」——
当前状态必须是 employed，旧记忆不能再被召回/注入，渲染里不能再问面试。
"""
import asyncio
import os
import sqlite3
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from amo_core import memory_state as ms  # noqa: E402


class FakeDB:
    def __init__(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self.kv = {}
        ms.ensure_state_schema(self.conn)

    def kv_get(self, key, default=None):
        return self.kv.get(key, default)

    def kv_set(self, key, value):
        self.kv[key] = value

    def get_profile(self, uid):
        relation = "普通" if uid == "u2" else "相恋"
        return {"uid": uid, "name": "他", "relation": relation,
                "private_umo": "private:1"}

    def active_profiles(self, since, limit=5):
        return []


class FakeLLM:
    def __init__(self, replies=None):
        self.replies = list(replies or [])
        self.calls = []

    async def extract_state_changes(self, umo, current_state, lines):
        self.calls.append((list(current_state or []), list(lines or [])))
        return self.replies.pop(0) if self.replies else []


class FakeEvent:
    def __init__(self, private=True, umo="private:1"):
        self._private = private
        self.unified_msg_origin = umo

    def is_private_chat(self):
        return self._private


class FakePlugin(ms.MemoryStateMixin):
    def __init__(self, replies=None, memories=None):
        self.db = FakeDB()
        self.llm = FakeLLM(replies)
        self.memories = list(memories or [])
        self.data_calls = []
        self.scheduled = []

    def cfg_bool(self, key, default=None):
        return True

    def _spawn(self, coro):
        self.scheduled.append(coro)

    async def _recent_by_uid(self, uid, limit=20, umo=""):
        return []

    async def _data_call(self, name, *args, **kwargs):
        self.data_calls.append((name, args))
        if name == "list_memories":
            return self.memories
        if name == "mark_superseded":
            return True
        return None

    def _data_bot_id(self):
        return "bot"

    def _is_admin(self, event):
        return False


def run(coro):
    return asyncio.run(coro)


def _update(value, label, confidence=0.95, **extra):
    item = {"topic": "employment", "slot": "status", "value": value,
            "label": label, "confidence": confidence,
            "validity": "current", "evidence": "test"}
    item.update(extra)
    return item


def _store(plugin):
    return plugin._state_store()


# ---------------------------------------------------------------- 核心回归

def test_interview_then_employed_overrides_and_filters_old_memory():
    plugin = FakePlugin(replies=[
        [_update("interviewing", "面试中", evidence="我准备去面试")],
        [_update("employed", "已入职", confidence=0.98, evidence="我已经进公司了")],
    ], memories=[{"id": 11, "content": "他准备去面试"},
                 {"id": 12, "content": "他喜欢猫"}])
    now = 1_800_000_000
    run(plugin._state_refresh("u1", "private:1", lines=["[他] 我准备去面试"],
                              reason="test", force=True))
    run(plugin._state_refresh("u1", "private:1", lines=["[他] 我已经进公司了"],
                              reason="test", force=True))
    store = _store(plugin)
    current = store.get("u1", "employment", "status")
    assert current["value"] == "employed"
    assert current["previous_value"] == "interviewing"
    history = store.history("u1")
    assert history and history[0]["old_value"] == "interviewing"
    assert history[0]["new_value"] == "employed"

    rendered = ms.render_state(store, "u1", "今天在公司食堂吃饭", now=now)
    assert "已入职" in rendered
    assert "面试有消息了吗" in rendered
    assert "面试中" not in rendered

    kept = ms.filter_memories(
        store, "u1",
        [{"content": "他准备去面试"}, {"content": "他喜欢猫"}],
        "今天在公司食堂吃饭", now=now)
    assert [item["content"] for item in kept] == ["他喜欢猫"]

    retired = [args for name, args in plugin.data_calls if name == "mark_superseded"]
    assert ("bot", 11) in retired
    assert ("bot", 12) not in retired


def test_first_employed_state_records_inferred_history():
    plugin = FakePlugin(replies=[
        [_update("employed", "已入职", confidence=0.95, evidence="我已经进公司了")],
    ], memories=[{"id": 1, "content": "他正在面试", "kind": "event",
                 "status": "active"}])
    run(plugin._state_refresh("u1", "private:1", lines=["[他] 我已经进公司了"],
                              reason="test", force=True))
    history = plugin._state_store().history("u1")
    assert history and history[0]["old_value"] == "seeking"
    assert history[0]["new_value"] == "employed"
    assert history[0]["reason"] == "inferred_from_old_memories"
    assert plugin._state_store().get("u1", "employment", "status")["previous_value"] == "seeking"


def test_retire_skips_episodic_digest_but_marks_state_memory():
    plugin = FakePlugin(memories=[
        {"id": 1, "content": "他正在面试", "kind": "event", "status": "active"},
        {"id": 2, "content": "【里程碑】他在外地参加面试", "kind": "milestone",
         "status": "active"},
    ])
    now = 1_800_000_000
    run(plugin._state_refresh("u1", "private:1",
                              lines=["[他] 我已经进公司了"],
                              reason="test", force=True))
    plugin.llm.replies = [[_update("employed", "已入职", evidence="我已经进公司了")]]
    # 上一步已经 created employed；这里再走一次退休逻辑
    run(plugin._state_retire_memories("u1", {
        "new": {"topic": "employment", "slot": "status", "value": "employed"},
        "old": None, "previous_value": "",
    }))
    retired = [args for name, args in plugin.data_calls if name == "mark_superseded"]
    assert ("bot", 1) in retired
    assert ("bot", 2) not in retired


def test_user_rementioning_interview_keeps_old_memory_for_context():
    plugin = FakePlugin()
    store = _store(plugin)
    update = ms.normalize_update(_update("employed", "已入职"), now=time.time())
    store.apply("u1", update)
    kept = ms.filter_memories(
        store, "u1", [{"content": "他准备去面试"}], "面试还有消息吗")
    assert len(kept) == 1


def test_same_state_does_not_duplicate_history():
    store = ms.StateStore(FakeDB())
    update = ms.normalize_update(_update("employed", "已入职"), now=1000)
    assert store.apply("u1", update, now=1000)["result"] == "created"
    assert store.apply("u1", update, now=2000)["result"] == "same"
    assert store.apply("u1", update, now=3000)["result"] == "same"
    assert len(store.history("u1")) == 0
    row = store.get("u1", "employment", "status")
    assert row["last_seen_at"] == 3000


def test_low_confidence_does_not_override():
    assert ms.normalize_update(_update("employed", "已入职", confidence=0.2)) is None
    store = ms.StateStore(FakeDB())
    store.apply("u1", ms.normalize_update(_update("employed", "已入职"), now=1000))
    # 低置信度归一化直接丢弃，current 不变
    assert store.get("u1", "employment", "status")["value"] == "employed"


def test_temporary_state_expires():
    store = ms.StateStore(FakeDB())
    update = ms.normalize_update({
        "topic": "activity", "slot": "current", "value": "working",
        "label": "在上班", "confidence": 0.9, "validity": "temporary",
        "expires_in_hours": 8,
    }, now=1000)
    store.apply("u1", update, now=1000)
    assert store.get("u1", "activity", "current")["value"] == "working"
    store.expire("u1", now=1000 + 9 * 3600)
    assert store.get("u1", "activity", "current") is None
    history = store.history("u1")
    assert history and history[0]["reason"] == "expired"


def test_render_skips_irrelevant_project_but_keeps_employment():
    store = ms.StateStore(FakeDB())
    now = 1000
    store.apply("u1", ms.normalize_update(_update("employed", "已入职"), now=now), now=now)
    store.apply("u1", ms.normalize_update({
        "topic": "project", "slot": "current", "value": "crawler",
        "label": "写爬虫", "confidence": 0.9, "validity": "current",
    }, now=now), now=now)
    plain = ms.render_state(store, "u1", "今天食堂饭不错", now=now)
    assert "已入职" in plain
    assert "写爬虫" not in plain
    work = ms.render_state(store, "u1", "你项目做得怎么样", now=now)
    assert "写爬虫" in work


def test_render_empty_state():
    assert ms.render_state(ms.StateStore(FakeDB()), "nobody", "随便") == ""


def test_employment_aliases():
    assert ms.normalize_update(_update("已入职", "已入职"))["value"] == "employed"
    assert ms.normalize_update(_update("面试中", "面试中"))["value"] == "interviewing"
    assert ms.normalize_update(_update("昨天去面试了", "面试"))["value"] == "interviewing"
    assert ms.normalize_update(_update("准备面试", "准备面试"))["value"] == "interviewing"
    assert ms.normalize_update(_update("不干了", "不干了"))["value"] == "unemployed"
    assert ms.normalize_update(_update("找到工作了", "找到工作"))["value"] == "employed"
    # 认不出的状态不写，避免把奇怪的值当当前状态
    assert ms.normalize_update(_update("不知道", "不知道", confidence=0.99)) is None


def test_health_rejects_sleep_habit_but_keeps_illness():
    assert ms.normalize_update({
        "topic": "health", "slot": "current", "value": "凌晨两点睡觉",
        "label": "习惯晚睡", "confidence": 0.9,
    }) is None
    assert ms.normalize_update({
        "topic": "health", "slot": "current", "value": "感冒",
        "label": "感冒", "confidence": 0.9,
    })["value"] == "感冒"


def test_slot_normalization():
    assert ms.normalize_update({
        "topic": "recent_event", "slot": "today", "value": "食堂吃饭",
        "label": "食堂吃饭", "confidence": 0.9,
    })["slot"] == "last"
    assert ms.normalize_update({
        "topic": "schedule", "slot": "current", "value": "明天面试",
        "label": "明天面试", "confidence": 0.9,
    })["slot"] == "today"


# ---------------------------------------------------------------- 消息门控

def test_state_note_strong_signal_returns_true_for_inline_update():
    plugin = FakePlugin()
    strong = plugin._state_note("u1", "我今天正式入职了", FakeEvent(private=True))
    assert strong is True
    assert not plugin.scheduled          # 强信号由 _learn 本轮同步 await
    dirty = plugin.db.kv_get("state_dirty:u1")
    assert dirty and dirty["strong"] is True


def test_state_note_weak_signal_schedules_refresh():
    plugin = FakePlugin()
    strong = plugin._state_note("u1", "今天公司食堂的饭不错", FakeEvent(private=True))
    assert strong is False
    assert plugin.scheduled
    for coro in plugin.scheduled:
        coro.close()


def test_state_note_weak_signal_is_throttled():
    plugin = FakePlugin()
    plugin.db.kv_set("state_last_check_ts:u1", time.time())
    plugin._state_note("u1", "今天公司食堂的饭不错", FakeEvent(private=True))
    assert not plugin.scheduled
    for coro in plugin.scheduled:
        coro.close()


def test_state_note_ignores_questions_about_interview():
    plugin = FakePlugin()
    strong = plugin._state_note("u1", "面试有消息了吗", FakeEvent(private=True))
    assert not strong
    assert not plugin.scheduled     # 问句不触发状态抽取


def test_state_note_skips_group_stranger():
    plugin = FakePlugin()
    plugin._state_note("u2", "我今天入职了", FakeEvent(private=False))
    assert not plugin.scheduled


def test_state_refresh_no_change_is_noop():
    plugin = FakePlugin(replies=[[]])
    result = run(plugin._state_refresh("u1", "private:1", lines=["[他] 今天食堂不错"],
                                       reason="test", force=True))
    assert result.get("changes") == 0
    assert plugin._state_store().all("u1") == []
