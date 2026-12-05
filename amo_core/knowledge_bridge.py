# -*- coding: utf-8 -*-
"""Shared PostgreSQL knowledge bridge.

A thin background queue around the HTTP SDK: chat never waits for a database
write, no local SQLite knowledge database is opened, and every item is isolated
in the shared knowledge.general domain. Personal facts and group-scoped
material are rejected by policy before writing.
"""
from __future__ import annotations

import hashlib
import logging
import os
import queue
import threading
import time

from .knowledge_rules import classify, reject_reason, looks_like_knowledge

try:
    from amo_data_client.compat import get_link as _get_shared_link
except Exception:  # pragma: no cover - SDK is installed by runtime deployment
    _get_shared_link = None

__all__ = [
    "KnowledgeBridge", "configure", "flush", "get_bridge",
    "observe_memory", "reset", "search_knowledge", "should_recall_knowledge",
]

_LOG = logging.getLogger("amo_knowledge")
DEFAULT_BATCH = 6
QUEUE_LIMIT = 512

_RECALL_HINTS = (
    "是什么", "什么是", "怎么", "如何", "为什么", "原理", "定义", "区别",
    "含义", "意味着", "有哪些", "包括什么", "查询", "资料", "知识", "标准",
)


def should_recall_knowledge(text: str) -> bool:
    body = str(text or "").strip()
    if len(body) < 6:
        return False
    return looks_like_knowledge(body) or any(word in body for word in _RECALL_HINTS)


class KnowledgeBridge:
    def __init__(self, plugin=None, *, base_dir: str = "", logger=None,
                 batch: int = DEFAULT_BATCH, enabled=None, retry=None, link=None):
        self.plugin = plugin
        # base_dir/retry remain accepted for compatibility; no local DB is opened.
        self.logger = logger or _LOG
        self.batch = max(1, int(batch))
        self._enabled = enabled
        self.link = link
        if self.link is None and _get_shared_link is not None:
            try:
                self.link = _get_shared_link(plugin, module="knowledge", logger=self.logger)
            except Exception as exc:
                self._warn_once("sdk", "共享知识库 SDK 不可用：%s" % exc)
        self._queue = queue.Queue(maxsize=QUEUE_LIMIT)
        self._thread = None
        self._lock = threading.Lock()
        self._closed = False
        self._inflight = 0
        self.counters = {
            "queued": 0, "dropped": 0, "processed": 0, "added": 0,
            "duplicate": 0, "skipped": 0, "failed": 0, "searched": 0,
        }

    def enabled(self) -> bool:
        if self._closed or str(os.environ.get("AMO_KNOWLEDGE_DISABLE") or "") == "1":
            return False
        if self._enabled is not None:
            configured = bool(self._enabled)
        else:
            try:
                configured = bool(self.plugin.cfg_bool("enable_knowledge_learn", True))
            except Exception:
                configured = (
                    str(os.environ.get("AMO_KNOWLEDGE") or "") == "1"
                    or str(os.environ.get("AMO_KNOWLEDGE_MODULES") or "") == "1"
                )
        if not configured or self.link is None:
            return False
        try:
            return bool(self.link.available())
        except Exception:
            return False

    def observe(self, item) -> bool:
        if not self.enabled():
            return False
        data = dict(item or {})
        data["content"] = str(data.get("content") or "").strip()
        if not data["content"]:
            return False
        # Never collapse a group record into the private persona domain.
        if str(data.get("scope") or "private").lower() == "group":
            self.counters["skipped"] += 1
            return False
        self._ensure_worker()
        try:
            self._queue.put_nowait(data)
        except queue.Full:
            self.counters["dropped"] += 1
            return False
        self.counters["queued"] += 1
        return True

    def flush(self, timeout: float = 5.0) -> bool:
        deadline = max(0.0, float(timeout or 0.0))
        waited = 0.0
        step = 0.02
        while waited <= deadline:
            with self._queue.mutex:
                pending = self._queue.unfinished_tasks
            if pending == 0 and self._inflight == 0:
                return True
            threading.Event().wait(step)
            waited += step
        return False

    def close(self) -> None:
        self._closed = True
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)
        # The SDK link is process-shared; do not close its HTTP client here.

    def search(self, query: str, *, limit: int = 3, budget_chars: int = 600) -> dict:
        if self.link is None:
            return {"ok": False, "items": [], "text": "", "reason": "shared_sdk_unavailable"}
        if str(os.environ.get("AMO_KNOWLEDGE_DISABLE") or "") == "1":
            return {"ok": False, "items": [], "text": "", "reason": "disabled"}
        try:
            if not self.link.available():
                return {"ok": False, "items": [], "text": "", "reason": "unavailable"}
            self.counters["searched"] += 1
            return self.link.search(query, limit=limit, budget_chars=budget_chars)
        except Exception as exc:
            self._warn_once("search", "共享知识检索失败：%s" % exc)
            return {"ok": False, "items": [], "text": "", "reason": str(exc)}

    def _ensure_worker(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._thread = threading.Thread(
                target=self._loop, name="amo-shared-knowledge", daemon=True
            )
            self._thread.start()

    def _loop(self) -> None:
        while not self._closed:
            try:
                first = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue
            batch = [first]
            while len(batch) < self.batch:
                try:
                    batch.append(self._queue.get_nowait())
                except queue.Empty:
                    break
            self._inflight += len(batch)
            try:
                self._handle(batch)
            except Exception as exc:
                self.counters["failed"] += len(batch)
                self._warn_once("handle", "共享知识处理失败：%s" % exc)
            finally:
                self._inflight -= len(batch)
                for _ in batch:
                    try:
                        self._queue.task_done()
                    except ValueError:
                        pass

    def _handle(self, batch) -> None:
        if self.link is None:
            self.counters["failed"] += len(batch)
            return
        for item in batch:
            content = str(item.get("content") or "").strip()
            source_type = str(item.get("source_type") or "chat_message")
            reason = reject_reason(content, source_type=source_type, min_chars=16)
            if reason:
                self.counters["processed"] += 1
                self.counters["skipped"] += 1
                continue

            profile = classify(content)
            uid = str(item.get("uid") or "").strip()
            origin_id = str(item.get("origin_id") or item.get("message_id") or "").strip()
            digest = hashlib.sha256(
                ("knowledge\0" + uid + "\0" + content).encode("utf-8")
            ).hexdigest()
            key = "knowledge:" + digest
            metadata = {
                "category": profile.get("category"),
                "topic": profile.get("topic"),
                "title": profile.get("title"),
                "summary": profile.get("summary"),
                "confidence": profile.get("confidence"),
                "reason": profile.get("reason"),
                "source_type": source_type,
                "source_uid_hash": hashlib.sha256(uid.encode("utf-8")).hexdigest() if uid else "",
            }

            result = None
            for attempt in range(3):
                try:
                    result = self.link.remember(
                        content,
                        kind="KNOWLEDGE_" + str(profile.get("category") or "GENERAL").upper(),
                        origin_id=origin_id or digest,
                        idempotency_key=key,
                        metadata=metadata,
                        source_type=source_type,
                        category="OTHER",
                    )
                except Exception as exc:
                    result = {"ok": False, "status": "error", "reason": str(exc)}
                if result.get("ok") or result.get("status") in {"denied", "disabled", "skipped", "unavailable"}:
                    break
                if attempt < 2:
                    time.sleep(0.2 * (2 ** attempt))

            self.counters["processed"] += 1
            status = str((result or {}).get("status") or "error")
            if status == "added":
                self.counters["added"] += 1
            elif status == "duplicate":
                self.counters["duplicate"] += 1
            elif status in {"skipped", "disabled"}:
                self.counters["skipped"] += 1
            else:
                self.counters["failed"] += 1

    def _warn_once(self, key: str, message: str, gap: float = 600.0) -> None:
        now = time.time()
        seen = getattr(self, "_warned", None)
        if seen is None:
            seen = {}
            self._warned = seen
        if now - seen.get(key, 0.0) < gap:
            return
        seen[key] = now
        try:
            self.logger.warning("[amo-knowledge] " + message)
        except Exception:
            pass


_BRIDGE = None
_BRIDGE_LOCK = threading.Lock()


def get_bridge(plugin=None, **kwargs) -> KnowledgeBridge:
    global _BRIDGE
    with _BRIDGE_LOCK:
        if _BRIDGE is None:
            _BRIDGE = KnowledgeBridge(plugin, **kwargs)
        elif plugin is not None and _BRIDGE.plugin is None:
            _BRIDGE.plugin = plugin
            if _get_shared_link is not None:
                try:
                    _BRIDGE.link = _get_shared_link(plugin, module="knowledge", logger=_BRIDGE.logger)
                except Exception:
                    _BRIDGE.link = None
        return _BRIDGE


def configure(plugin=None, **kwargs) -> KnowledgeBridge:
    global _BRIDGE
    with _BRIDGE_LOCK:
        if _BRIDGE is not None:
            try:
                _BRIDGE.close()
            except Exception:
                pass
        _BRIDGE = KnowledgeBridge(plugin, **kwargs)
        return _BRIDGE


def observe_memory(plugin, item) -> bool:
    try:
        return get_bridge(plugin).observe(item)
    except Exception:
        return False


def search_knowledge(query: str, plugin=None, *, limit: int = 3, budget_chars: int = 600) -> dict:
    try:
        return get_bridge(plugin).search(query, limit=limit, budget_chars=budget_chars)
    except Exception as exc:
        return {"ok": False, "items": [], "text": "", "reason": str(exc)}


def flush(timeout: float = 5.0) -> bool:
    bridge = _BRIDGE
    return True if bridge is None else bridge.flush(timeout)


def reset() -> None:
    global _BRIDGE
    with _BRIDGE_LOCK:
        if _BRIDGE is not None:
            try:
                _BRIDGE.close()
            except Exception:
                pass
        _BRIDGE = None
