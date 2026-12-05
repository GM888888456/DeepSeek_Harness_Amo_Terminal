import asyncio

from amo_core.context import ContextMixin


class FakeEvent:
    def is_private_chat(self):
        return True


class FakeHub:
    active_name = "amo_data"

    def __init__(self, *, allowed=True, rows=None):
        self.allowed = allowed
        self.rows = rows or []

    def should_recall(self, text, private):
        return self.allowed

    async def recall(self, uid, text, limit, scope, group_id, event=None):
        return list(self.rows)


class FakeContext(ContextMixin):
    def __init__(self, hub, remote_rows=None):
        self.hub = hub
        self.remote_rows = remote_rows or []
        self.remote_calls = 0

    def cfg_int(self, key, default=0):
        return {
            "memory_recall_limit": 6,
            "memory_inject_max_chars": 1200,
        }.get(key, default)

    def cfg_str(self, key, default=""):
        return "lean" if key == "context_style" else default

    def _memory_hub(self):
        return self.hub

    async def _data_platform_recall(self, uid, text, limit, event=None):
        self.remote_calls += 1
        return list(self.remote_rows)


def test_live_recall_merges_shared_memory_even_when_local_provider_is_active():
    host = FakeContext(
        FakeHub(rows=[{
            "content": "本地短期记忆：刚才聊过天气。",
            "source": "amo_data",
            "tier": 1,
        }]),
        remote_rows=[{
            "content": "沈心沫和墨辞烟从小一起长大。",
            "source": "amo_data_platform",
            "life_track": "RELATIONSHIPS",
            "verification": "CONFIRMED_BY_USER",
            "tier": 2,
        }],
    )
    memories, rendered = asyncio.run(
        host._recall("spouse-uid", "你们小时候是什么关系？", FakeEvent())
    )
    assert host.remote_calls == 1
    assert any(item["source"] == "amo_data_platform" for item in memories)
    assert "沈心沫和墨辞烟从小一起长大" in rendered
    assert "长期记忆" in rendered


def test_full_local_cache_cannot_starve_shared_long_term_memories():
    local_rows = [{
        "content": f"本地短期记忆 {index}。",
        "source": "amo_data",
        "tier": 1,
    } for index in range(6)]
    remote_rows = [{
        "content": f"共享长期经历 {index}。",
        "source": "amo_data_platform",
        "tier": 2,
    } for index in range(2)]
    host = FakeContext(FakeHub(rows=local_rows), remote_rows=remote_rows)
    memories, rendered = asyncio.run(
        host._recall("spouse-uid", "你们以前的经历", FakeEvent())
    )
    assert len(memories) == 6
    assert sum(item["source"] == "amo_data_platform" for item in memories) == 2
    assert "共享长期经历 0" in rendered


def test_live_recall_does_not_bypass_attention_policy_for_remote_memory():
    host = FakeContext(FakeHub(allowed=False), remote_rows=[{
        "content": "这条不应该被召回。",
        "source": "amo_data_platform",
    }])
    memories, rendered = asyncio.run(
        host._recall("spouse-uid", "群聊中一条很长的无关消息", FakeEvent())
    )
    assert host.remote_calls == 0
    assert memories == []
    assert rendered == ""
