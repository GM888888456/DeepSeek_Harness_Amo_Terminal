from amo_core.knowledge_bridge import KnowledgeBridge, should_recall_knowledge


class FakeSharedLink:
    def __init__(self):
        self.writes = []
        self.searches = []

    def available(self):
        return True

    def remember(self, content, **kwargs):
        self.writes.append((content, kwargs))
        return {"ok": True, "status": "added", "id": "memory-1"}

    def search(self, query, **kwargs):
        self.searches.append((query, kwargs))
        return {"ok": True, "items": [], "text": "SQLite WAL 的简要说明"}


def test_knowledge_bridge_writes_to_shared_api_and_skips_group_records():
    link = FakeSharedLink()
    bridge = KnowledgeBridge(enabled=True, link=link)
    try:
        accepted = bridge.observe({
            "content": "SQLite WAL 模式通过预写日志保证事务提交的原子性和并发读取。",
            "source_type": "chat_message",
            "uid": "private-user",
            "scope": "private",
            "origin_id": "message-1",
        })
        assert accepted is True
        assert bridge.flush(timeout=2.0) is True
        assert len(link.writes) == 1
        assert link.writes[0][1]["category"] == "OTHER"

        rejected = bridge.observe({
            "content": "SQLite WAL 模式通过预写日志保证事务提交的原子性和并发读取。",
            "source_type": "chat_message",
            "uid": "group-user",
            "scope": "group",
            "group_id": "group-1",
        })
        assert rejected is False
        assert len(link.writes) == 1
        assert bridge.counters["added"] == 1
        assert bridge.counters["skipped"] >= 1
    finally:
        bridge.close()


def test_knowledge_recall_only_triggers_on_knowledge_queries():
    assert should_recall_knowledge("SQLite WAL 是什么？")
    assert should_recall_knowledge("为什么数据库需要索引")
    assert not should_recall_knowledge("在吗")
    assert not should_recall_knowledge("哈哈哈哈")


def test_knowledge_bridge_no_longer_opens_local_sqlite():
    from pathlib import Path

    source = (Path(__file__).parents[1] / "amo_core" / "knowledge_bridge.py").read_text(encoding="utf-8")
    assert "KnowledgeManager" not in source
    assert "KnowledgeService" not in source
    assert "sqlite3" not in source
    assert "amo_data_client.compat" in source


def test_context_injects_knowledge_only_for_private_relevant_queries():
    from pathlib import Path

    source = (Path(__file__).parents[1] / "amo_core" / "context.py").read_text(encoding="utf-8")
    assert "event.is_private_chat()" in source
    assert "should_recall_knowledge(_knowledge_query)" in source
    assert "【可复用知识（待核验内容只能作为线索，不可当作已证实事实）】" in source
    assert "asyncio.to_thread(" in source


def test_bridge_search_uses_shared_knowledge_link():
    link = FakeSharedLink()
    bridge = KnowledgeBridge(enabled=True, link=link)
    result = bridge.search("SQLite WAL 是什么？", limit=2, budget_chars=240)
    assert result["ok"] is True
    assert result["text"] == "SQLite WAL 的简要说明"
    assert link.searches[0][0] == "SQLite WAL 是什么？"
    assert link.searches[0][1]["limit"] == 2
    bridge.close()
