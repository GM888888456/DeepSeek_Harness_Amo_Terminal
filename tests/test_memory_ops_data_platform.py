import asyncio
import os
from unittest.mock import patch
from uuid import uuid4

from amo_core.memory_ops import MemoryOpsMixin


class PrivateEvent:
    def is_private_chat(self):
        return True


class RemoteGateway:
    enabled = True

    def __init__(self):
        self.calls = []

    async def retrieve_context(self, query, **kwargs):
        self.calls.append((query, kwargs))
        return {
            "items": [{
                "id": "remote-memory",
                "title": "青梅竹马",
                "body": "沈心沫和墨辞烟从小一起长大。",
                "verification": "CONFIRMED_BY_USER",
                "life_stage": "PRE_PRIMARY",
                "life_track": "RELATIONSHIPS",
                "source_ref": "conversation:2026-12-05",
            }],
            "count": 1,
            "request_id": "req-life-history",
        }


def test_committed_memory_hook_forwards_structured_metadata_to_bridge():
    host = MemoryOpsMixin()
    metadata = {
        "life_stage": "POST_25",
        "life_track": "DAILY_LIFE",
        "event_precision": "DAY",
        "event_start": "2026-12-05T00:00:00+08:00",
    }
    with patch("amo_core.knowledge_bridge.observe_memory") as observe:
        host._knowledge_observe(
            "spouse-uid", "25岁以后的一件有日期的生活事件。",
            "fact", "private", metadata=metadata,
        )
    payload = observe.call_args.args[1]
    assert payload["metadata"] == metadata


def test_shared_recall_is_topic_routed_and_private_scoped():
    gateway = RemoteGateway()
    host = MemoryOpsMixin()
    with patch("amo_core.knowledge.AmoDataGateway.from_env", return_value=gateway):
        items = asyncio.run(host._data_platform_recall("other-user", "你们小时候是什么关系？", 4, PrivateEvent()))
    assert len(items) == 1
    assert items[0]["source"] == "amo_data_platform"
    assert items[0]["life_track"] == "RELATIONSHIPS"
    assert gateway.calls[0][1]["scope_type"] == "private"
    assert gateway.calls[0][1]["visibility"] == ["PUBLIC"]
    assert "life_history.relationships" in gateway.calls[0][1]["domains"]


def test_shared_recall_keeps_group_scope_separate():
    gateway = RemoteGateway()

    class GroupEvent:
        def is_private_chat(self):
            return False

        def get_group_id(self):
            return "123456789"

    host = MemoryOpsMixin()
    with patch("amo_core.knowledge.AmoDataGateway.from_env", return_value=gateway):
        items = asyncio.run(host._data_platform_recall("other-user", "群里聊过什么", 4, GroupEvent()))
    assert items
    assert gateway.calls[0][1]["scope_type"] == "group"
    assert gateway.calls[0][1]["scope_entity_id"] == "123456789"


def test_relationship_memories_are_visible_only_to_configured_spouse_uid():
    gateway = RemoteGateway()
    host = MemoryOpsMixin()
    with patch.dict(os.environ, {"AMO_DATA_RELATIONSHIP_UID": "spouse-uid"}):
        with patch("amo_core.knowledge.AmoDataGateway.from_env", return_value=gateway):
            asyncio.run(host._data_platform_recall("spouse-uid", "婚礼是什么时候？", 4, PrivateEvent()))
    assert gateway.calls[0][1]["visibility"] == ["PRIVATE", "RELATIONSHIP", "PUBLIC"]
    assert gateway.calls[0][1]["scope_entity_id"] == "spouse-uid"


def test_shared_recall_fails_closed_without_a_message_event():
    gateway = RemoteGateway()
    host = MemoryOpsMixin()
    with patch("amo_core.knowledge.AmoDataGateway.from_env", return_value=gateway):
        assert asyncio.run(host._data_platform_recall("spouse-uid", "回忆一下", 4)) == []
    assert gateway.calls == []


def test_remote_recall_failure_falls_back_without_raising():
    class BrokenGateway:
        enabled = True

        async def retrieve_context(self, query, **kwargs):
            raise TimeoutError("remote timeout")

    host = MemoryOpsMixin()
    with patch("amo_core.knowledge.AmoDataGateway.from_env", return_value=BrokenGateway()):
        assert asyncio.run(host._data_platform_recall("other-user", "回忆一下", 4, PrivateEvent())) == []
