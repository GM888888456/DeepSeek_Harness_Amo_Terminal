# -*- coding: utf-8 -*-
"""Amo capability router.

The router is deliberately silent: classification is local and deterministic.
A domain handler is only scheduled after an explicit capability intent is detected
(or a caller explicitly submits that capability). It never calls an LLM by itself.
"""
from __future__ import annotations

import asyncio
import re
import time
import uuid
from typing import Any, Awaitable, Callable

_PATTERNS = {
    "medical": re.compile(r"(生病|感冒|发烧|低烧|咳嗽|头疼|头痛|肚子疼|胃疼|腹痛|恶心|呕吐|腹泻|拉肚子|疼痛|症状|吃药|药物|看病|医院|医生|治疗|经期|月经|痛经|排卵|激素|内分泌|身体不舒服)"),
    "finance": re.compile(r"(股票|持仓|投资|期货|股市|加仓|减仓|买入|卖出|杠杆|盈亏|浮盈|浮亏|行情|基金|资产|账户|爆仓|余额|存款|工资|转账|账单|消费|预算|还款)"),
    "investment": re.compile(r"(股票|持仓|投资|期货|股市|加仓|减仓|买入|卖出|杠杆|盈亏|浮盈|浮亏|行情|基金|爆仓|仓位|股价|止盈|止损|建仓|平仓)"),
    "market": re.compile(r"(公司|经营|审批|签署|合同|文件|项目|部门|员工|奖金|降本|供应商|商品目录|商品价格|采购|市场报价)"),
    "relationship": re.compile(r"(朋友|同事|同学|亲戚|家人|关系|认识|熟悉|谁和谁|我和|你和|他和|她和|这个人是谁|那个人是谁)"),
    "wardrobe": re.compile(r"(衣柜|穿什么|换衣服|换装|搭配|穿搭|衣服|裙子|外套|鞋子|发型)"),
    "image": re.compile(r"(拍照|拍一张|拍张|自拍|照片发我|发张照片|发张图|给我看看照片|画一张|画个图)"),
    "voice": re.compile(r"(语音|发语音|说出来|读出来|用声音|语音消息)"),
}
_MEMORY_RECALL = re.compile(r"(记得|记忆|之前|上次|以前|什么时候|哪天|说过|提过|答应|约定|承诺|计划|当时|回忆|翻一下|查一下记录|你还记得)")
_WEATHER_RE = re.compile(r"(天气|下雨|下雪|降温|温度|气温|打雷|台风|暴雨|天气预报)")


def detect_capabilities(text: str) -> frozenset[str]:
    """Return only domains relevant to the current message."""
    value = str(text or "")
    return frozenset(name for name, pattern in _PATTERNS.items() if pattern.search(value))


def needs_memory_recall(text: str) -> bool:
    """Long-term memory is read only for explicit recollection/context requests."""
    return bool(_MEMORY_RECALL.search(str(text or "")))


def needs_weather_context(text: str) -> bool:
    return bool(_WEATHER_RE.search(str(text or "")))


class CapabilityRouter:
    """Small async dispatcher with in-flight dedupe and bounded task history.

    Register deterministic/plugin handlers from Terminal. No handler is called
    during ordinary chat unless the caller submits a detected capability.
    """

    def __init__(self, *, timeout: float = 45.0, history_limit: int = 100):
        self.timeout = max(1.0, float(timeout))
        self.history_limit = max(10, int(history_limit))
        self.handlers: dict[str, Callable[..., Awaitable[Any]]] = {}
        self.tasks: dict[str, dict[str, Any]] = {}
        self._inflight: dict[tuple[str, str], str] = {}

    def register(self, capability: str, handler: Callable[..., Awaitable[Any]]) -> None:
        if not callable(handler):
            raise TypeError("handler must be awaitable callable")
        self.handlers[str(capability)] = handler

    def submit(self, capability: str, session: str = "", **payload: Any) -> str | None:
        capability = str(capability or "")
        handler = self.handlers.get(capability)
        if handler is None:
            return None
        key = (capability, str(session or ""))
        existing = self._inflight.get(key)
        if existing and self.tasks.get(existing, {}).get("status") == "running":
            return existing
        task_id = uuid.uuid4().hex[:12]
        self.tasks[task_id] = {
            "id": task_id, "capability": capability, "session": str(session or ""),
            "status": "running", "created_at": time.time(), "result": None, "error": "",
        }
        self._inflight[key] = task_id
        asyncio.create_task(self._run(task_id, key, handler, payload))
        self._trim()
        return task_id

    async def _run(self, task_id, key, handler, payload):
        record = self.tasks[task_id]
        try:
            result = await asyncio.wait_for(handler(**payload), timeout=self.timeout)
            record.update(status="done", result=result, finished_at=time.time())
        except asyncio.CancelledError:
            record.update(status="cancelled", finished_at=time.time())
            raise
        except Exception as exc:
            record.update(status="failed", error=str(exc)[:300], finished_at=time.time())
        finally:
            if self._inflight.get(key) == task_id:
                self._inflight.pop(key, None)

    def status(self, task_id: str) -> dict[str, Any]:
        return dict(self.tasks.get(str(task_id or ""), {}))

    def _trim(self):
        if len(self.tasks) <= self.history_limit:
            return
        removable = [key for key, row in self.tasks.items() if row.get("status") != "running"]
        for key in removable[:max(0, len(self.tasks) - self.history_limit)]:
            self.tasks.pop(key, None)
