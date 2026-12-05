# -*- coding: utf-8 -*-
import asyncio
import json
import os
import unittest
from unittest.mock import patch
from uuid import uuid4

from amo_core.knowledge.data_platform import AmoDataGateway
from amo_shared.knowledge_link import KnowledgeLink


class FakeClient:
    def __init__(self, base_url, token, *, timeout=8.0):
        self.base_url = base_url
        self.token = token
        self.timeout = timeout
        self.calls = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        return None

    async def health(self):
        return {"status": "ready"}

    async def retrieve_context(self, **query):
        self.calls.append(("retrieve", query))
        return {
            "items": [{
                "id": "remote-1", "domain": "persona", "title": "角色设定",
                "body": "她重视承诺。", "verification": "OBSERVED",
                "source_ref": "terminal:knowledge:abc",
            }],
            "count": 1, "request_id": "req-1",
        }

    async def create_memory(self, **record):
        self.calls.append(("create", record))
        return {"id": str(uuid4()), "verification": record["verification"]}


class AmoDataGatewayTests(unittest.TestCase):
    def setUp(self):
        self.owner = str(uuid4())
        self.clients = []

        def factory(base_url, token, *, timeout=8.0):
            client = FakeClient(base_url, token, timeout=timeout)
            self.clients.append(client)
            return client

        self.gateway = AmoDataGateway(
            "https://data.example.test", "test-token", self.owner,
            client_factory=factory,
        )

    def test_gateway_requires_all_credentials_and_valid_owner_uuid(self):
        self.assertFalse(AmoDataGateway("https://data.example.test", "token", "").enabled)
        self.assertFalse(AmoDataGateway("https://data.example.test", "token", "not-a-uuid").enabled)
        self.assertTrue(self.gateway.enabled)

    def test_memory_payload_maps_scope_verification_and_event_time(self):
        entry = {
            "id": "local-entry-1",
            "content": "Amo答应在下周完成项目交接。",
            "category": "persona",
            "title": "项目承诺",
            "summary": "下周完成项目交接",
            "status": "active",
            "verification_level": "inferred",
            "confidence": 0.83,
            "metadata": json.dumps({
                "event_start": "2026-12-05T10:00:00+08:00",
                "event_end": "2026-12-05T18:00:00+08:00",
                "clarity": "PRECISE",
                "importance": 88,
                "emotional_context": {"mood": "determined"},
                "life_stage": "POST_25",
                "life_track": "DAILY_LIFE",
                "event_category": "DAILY_LIFE",
                "age_start_month": 312,
                "age_end_month": 312,
            }),
        }
        group_id = str(uuid4())
        payload = self.gateway.memory_payload(
            entry, scope_type="group", scope_entity_id=group_id
        )
        self.assertEqual(payload["owner_entity_id"], self.owner)
        self.assertEqual(payload["participants"], [self.owner, group_id])
        self.assertEqual(payload["domain"], "persona")
        self.assertEqual(payload["visibility"], "GROUP")
        self.assertEqual(payload["participants"], [self.owner, group_id])
        self.assertEqual(payload["verification"], "INFERRED")
        self.assertEqual(payload["event_precision"], "DAY")
        self.assertEqual(payload["importance"], 88)
        self.assertEqual(payload["clarity"], "PRECISE")
        self.assertEqual(payload["emotional_context"], {"mood": "determined"})
        self.assertEqual(payload["life_stage"], "POST_25")
        self.assertEqual(payload["life_track"], "DAILY_LIFE")
        self.assertEqual(payload["event_category"], "DAILY_LIFE")
        self.assertEqual(payload["age_start_month"], 312)
        self.assertEqual(payload["age_end_month"], 312)
        self.assertTrue(payload["idempotency_key"].startswith("terminal:knowledge:"))
        self.assertEqual(
            payload["idempotency_key"],
            self.gateway.memory_payload(entry, scope_type="group", scope_entity_id=group_id)["idempotency_key"],
        )

    def test_group_memory_requires_registered_group_entity(self):
        entry = {"id": "group-entry", "content": "群内约定只在本群有效。"}
        with self.assertRaisesRegex(ValueError, "registered group entity"):
            self.gateway.memory_payload(entry, scope_type="group")
        group_id = str(uuid4())
        payload = self.gateway.memory_payload(
            entry, scope_type="group", scope_entity_id=group_id
        )
        self.assertEqual(payload["visibility"], "GROUP")
        self.assertEqual(payload["participants"], [self.owner, group_id])

    def test_group_chat_id_can_resolve_through_explicit_entity_map(self):
        group_id = "123456789"
        entity_id = str(uuid4())
        with patch.dict(os.environ, {
            "AMO_DATA_GROUP_ENTITY_MAP": json.dumps({group_id: entity_id})
        }):
            payload = self.gateway.memory_payload(
                {"id": "mapped-group", "content": "群聊中确认的长期事实。"},
                scope_type="group", scope_entity_id=group_id,
            )
            self.assertEqual(payload["participants"], [self.owner, entity_id])
            self.assertEqual(payload["visibility"], "GROUP")

    def test_group_retrieval_is_anchored_to_group_not_owner(self):
        group_id = str(uuid4())
        asyncio.run(self.gateway.retrieve_context(
            "群内约定", scope_type="group", scope_entity_id=group_id
        ))
        method, query = self.clients[0].calls[0]
        self.assertEqual(method, "retrieve")
        self.assertEqual(query["entity_ids"], [group_id])
        self.assertEqual(query["scope_type"], "GROUP")
        self.assertEqual(query["scope_entity_id"], group_id)
        self.assertEqual(query["visibility"], ["GROUP", "PUBLIC"])

    def test_private_retrieval_rejects_group_visibility(self):
        with self.assertRaisesRegex(ValueError, "requires an explicit group"):
            asyncio.run(self.gateway.retrieve_context(
                "群内约定", visibility=["GROUP", "PUBLIC"]
            ))

    def test_private_visibility_requires_configured_spouse_uid(self):
        with self.assertRaisesRegex(ValueError, "configured relationship UID"):
            asyncio.run(self.gateway.retrieve_context(
                "relationship recall", visibility=["PRIVATE", "RELATIONSHIP", "PUBLIC"]
            ))
        with patch.dict(os.environ, {"AMO_DATA_RELATIONSHIP_UID": "spouse-uid"}):
            asyncio.run(self.gateway.retrieve_context(
                "relationship recall", scope_entity_id="spouse-uid",
                visibility=["PRIVATE", "RELATIONSHIP", "PUBLIC"],
            ))
        method, query = self.clients[0].calls[0]
        self.assertEqual(method, "retrieve")
        self.assertEqual(query["visibility"], ["PRIVATE", "RELATIONSHIP", "PUBLIC"])

    def test_group_retrieval_rejects_private_visibility(self):
        with self.assertRaisesRegex(ValueError, "cannot include private"):
            asyncio.run(self.gateway.retrieve_context(
                "群内约定", scope_type="group", scope_entity_id=str(uuid4()),
                visibility=["GROUP", "PRIVATE"],
            ))

    def test_create_memory_uses_shared_sdk_contract(self):
        entry = {"id": "local-2", "content": "长期记忆内容", "category": "general"}
        with patch.dict(os.environ, {"AMO_DATA_RELATIONSHIP_UID": "spouse-uid"}):
            result = asyncio.run(self.gateway.create_memory(entry, scope_entity_id="spouse-uid"))
        self.assertEqual(result["verification"], "UNCONFIRMED")
        method, payload = self.clients[0].calls[0]
        self.assertEqual(method, "create")
        self.assertEqual(payload["owner_entity_id"], self.owner)
        self.assertEqual(payload["event_precision"], "UNKNOWN")
        self.assertEqual(payload["visibility"], "RELATIONSHIP")

    def test_retrieval_always_scopes_to_owner_and_bounds_query(self):
        result = asyncio.run(self.gateway.retrieve_context(
            "  需要回忆的上下文  ", domains=["persona", "relationship"],
            entity_ids=["not-a-uuid"], limit=99,
        ))
        self.assertEqual(result["count"], 1)
        method, query = self.clients[0].calls[0]
        self.assertEqual(method, "retrieve")
        self.assertEqual(query["query"], "需要回忆的上下文")
        self.assertEqual(query["domains"], ["persona", "relationship"])
        self.assertEqual(query["entity_ids"], [self.owner])
        self.assertEqual(query["limit"], 50)
        self.assertFalse(query["include_proposed"])

    def test_post25_timestamp_is_mapped_to_day_precision(self):
        with patch.dict(os.environ, {"AMO_DATA_RELATIONSHIP_UID": "spouse-uid"}):
            payload = self.gateway.memory_payload({
                "id": "post25-day",
                "content": "25岁之后有明确日期的生活事件。",
                "metadata": {
                    "life_stage": "POST_25",
                    "event_start": "2026-12-05T00:00:00+08:00",
                },
            }, scope_entity_id="spouse-uid")
        self.assertEqual(payload["event_precision"], "DAY")
        self.assertEqual(payload["life_stage"], "POST_25")

    def test_day_precision_without_a_grounded_date_is_downgraded_to_unknown(self):
        with patch.dict(os.environ, {"AMO_DATA_RELATIONSHIP_UID": "spouse-uid"}):
            payload = self.gateway.memory_payload({
                "id": "undated-day",
                "content": "某个具体日期发生的事情，但日期没有被提供。",
                "metadata": {"event_precision": "DAY", "life_stage": "POST_25"},
            }, scope_entity_id="spouse-uid")
        self.assertEqual(payload["event_precision"], "UNKNOWN")
        self.assertIsNone(payload["event_start"])

    def test_private_retrieval_does_not_include_relationship_visibility_by_default(self):
        asyncio.run(self.gateway.retrieve_context("private recall"))
        method, query = self.clients[0].calls[0]
        self.assertEqual(method, "retrieve")
        self.assertEqual(query["visibility"], ["PUBLIC"])

    def test_private_memory_can_be_explicitly_marked_relationship_only(self):
        with patch.dict(os.environ, {"AMO_DATA_RELATIONSHIP_UID": "spouse-uid"}):
            payload = self.gateway.memory_payload({
                "id": "spouse-memory",
                "content": "夫妻之间确认的私密共同经历。",
                "metadata": {"visibility": "RELATIONSHIP"},
            }, scope_entity_id="spouse-uid")
        self.assertEqual(payload["visibility"], "RELATIONSHIP")

    def test_private_memory_write_rejects_unconfigured_or_unapproved_user(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, "configured relationship UID"):
                self.gateway.memory_payload(
                    {"id": "private-memory", "content": "不应跨用户写入的私密信息。"},
                    scope_entity_id="unapproved-user",
                )

    def test_invalid_naive_event_time_is_not_sent(self):
        entry = {
            "id": "local-3", "content": "内容",
            "metadata": {"event_start": "2026-12-05T10:00:00"},
        }
        with patch.dict(os.environ, {"AMO_DATA_RELATIONSHIP_UID": "spouse-uid"}):
            payload = self.gateway.memory_payload(entry, scope_entity_id="spouse-uid")
        self.assertEqual(payload["event_precision"], "UNKNOWN")
        self.assertIsNone(payload["event_start"])

    def test_shared_knowledge_link_search_is_local_first_and_remote_opt_in(self):
        class RemoteGateway:
            enabled = True
            async def retrieve_context(self, query, **kwargs):
                return {
                    "items": [{
                        "id": "remote-2", "domain": "persona",
                        "title": "远端记忆", "body": "这是远端补充内容。",
                        "verification": "OBSERVED",
                    }],
                    "count": 1, "request_id": "req-remote",
                }
        link = KnowledgeLink(module="terminal")
        link.search = lambda query, **kwargs: {
            "ok": True, "items": [{"content": "本地记忆"}],
            "text": "本地记忆", "chars": 4,
        }
        with patch("amo_core.knowledge.AmoDataGateway.from_env", return_value=RemoteGateway()):
            result = asyncio.run(link.search_async("记忆", budget_chars=200))
        self.assertTrue(result["ok"])
        self.assertEqual(result["source"], "hybrid")
        self.assertEqual(len(result["items"]), 2)
        self.assertLessEqual(result["chars"], 200)
        self.assertTrue(result["text"].startswith("本地记忆"))
        self.assertIn("远端补充内容", result["text"])

    def test_knowledge_link_forwards_explicit_group_scope_to_remote(self):
        captured = {}

        class RemoteGateway:
            enabled = True
            async def retrieve_context(self, query, **kwargs):
                captured.update(kwargs)
                return {"items": [], "count": 0, "request_id": "req-group"}

        link = KnowledgeLink(module="terminal")
        link.search = lambda query, **kwargs: {
            "ok": True, "items": [], "text": "", "chars": 0,
        }
        group_id = str(uuid4())
        with patch("amo_core.knowledge.AmoDataGateway.from_env", return_value=RemoteGateway()):
            result = asyncio.run(link.search_async(
                "群聊上下文", scope_type="group", scope_entity_id=group_id,
                visibility=["GROUP", "PUBLIC"],
            ))
        self.assertTrue(result["ok"])
        self.assertEqual(captured["scope_type"], "group")
        self.assertEqual(captured["scope_entity_id"], group_id)
        self.assertEqual(captured["visibility"], ["GROUP", "PUBLIC"])

    def test_content_over_platform_limit_is_rejected_not_truncated(self):
        with patch.dict(os.environ, {"AMO_DATA_RELATIONSHIP_UID": "spouse-uid"}):
            with self.assertRaisesRegex(ValueError, "exceeds data-platform limit"):
                self.gateway.memory_payload(
                    {"content": "x" * 30001}, scope_entity_id="spouse-uid"
                )


if __name__ == "__main__":
    unittest.main()
