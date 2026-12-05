# -*- coding: utf-8 -*-
"""Amo 终端 · 记忆读写（MemoryOpsMixin）

从 main.py 的 HumanCorePlugin 整块搬出来的方法，方法体逐行未改。
由 HumanCorePlugin(..., MemoryOpsMixin, Star) 混入，self.* 照旧可用。

注意：常量/工具只在这里或 amo_core 里有一份，不要在 main.py 再定义一份。
"""
from __future__ import annotations

import asyncio
import difflib
import hashlib
import inspect
import json
import math
import os
import random
import re
import sqlite3
import threading
import time
import uuid
from datetime import date, datetime, timedelta, timezone

try:
    from astrbot.api import logger
except Exception:  # pragma: no cover
    import logging

    logger = logging.getLogger("amo_terminal")

from .shared import *



class MemoryOpsMixin:

    async def _write_memory_checked(self, uid, content, kind="fact", tier=1, scope="private", group_id="", metadata=None):
        """写一条记忆并返回是否真的成功；失败打 warning，调用方据此决定要不要标记。

        scope/group_id 必须一路传到数据终端：群聊写入 private、群聊却按 group 读，
        就会表现为“群里聊过但她完全不记得”。
        """
        if _mem_prepare is not None:
            try:
                allowed, fixed, why = _mem_prepare(self.db, str(uid), content, _now(), now_ts())
            except Exception:
                allowed, fixed, why = True, content, "guard_error"
            if not allowed:
                logger.debug("[amo] 记忆没写（%s）: %s" % (why, str(content)[:40]))
                return False
            content = fixed
        hub = self._memory_hub()
        level = to_int(tier, 1)
        importance = 0.75 if level >= 2 else (0.55 if level == 1 else 0.35)
        if hub is not None and hub.writable():
            try:
                result = await hub.remember(str(uid), content, str(kind or "fact"), importance, scope, group_id)
            except Exception as exc:
                logger.warning("[amo] 记忆写入异常: %s" % exc)
                result = {"ok": False}
            if isinstance(result, dict) and result.get("ok"):
                self._memory_committed(uid, content)
                self._knowledge_observe(uid, content, kind, scope, group_id, metadata=metadata)
                return True
            logger.warning(
                "[amo] 记忆没写进去（%s）: %s" % ((result or {}).get("reason", "?"), str(content)[:40])
            )
            return False
        if self._data_mem() is not None:
            try:
                result = await self._data_memory_write(uid, content, kind, tier, scope, group_id)
            except Exception:
                result = False
            if result:
                self._memory_committed(uid, content)
                self._knowledge_observe(uid, content, kind, scope, group_id, metadata=metadata)
                return True
        return False

    def _knowledge_observe(self, uid, content, kind="fact", scope="private", group_id="",
                           screener="", metadata=None):
        """AKC 旁路学习：把「可能有长期价值的知识」丢进知识库线程，立刻返回。

        - 开关、规则筛（人物事实/太短/问题）、写入全部在 knowledge_bridge 里；
        - 这里只负责「喊一声」，任何异常都吞掉——记忆已经写成功了，知识库不该反过来
          影响聊天。
        """
        try:
            from .knowledge_bridge import observe_memory
            observe_memory(self, {
                "content": content,
                "kind": kind,
                "uid": str(uid),
                "scope": scope,
                "group_id": str(group_id or ""),
                "screener": str(screener or ""),
                "metadata": dict(metadata) if isinstance(metadata, dict) else {},
            })
        except Exception as exc:
            logger.debug("[amo] AKC 观察失败（忽略）: %s" % exc)

    def _knowledge_observe_text(self, uid, text, scope="private", group_id=""):
        """聊天原文里「像知识」的句子也收一份进 AKC。

        2026-12-04（用户：装了一两天什么都没学）：以前知识库只吃
        ``extract_facts`` 的产出——「他上班」「他计划二月回去参加相亲节目」——
        这些按设计全是人物事实，规则筛一律拒，所以两天只写进去 2 条餐饮记录。
        这里补上「原文」入口：只有像知识/技术的句子才进队列，人物事实仍然被筛掉。
        """
        body = str(text or "").strip()
        if not (12 <= len(body) <= 400):
            return
        try:
            try:
                from .knowledge.classifier import is_question, looks_like_knowledge
            except ImportError:
                from knowledge.classifier import is_question, looks_like_knowledge  # type: ignore
            if is_question(body) or not looks_like_knowledge(body):
                return
        except Exception:
            return
        self._knowledge_observe(uid, body, "message", scope, group_id,
                                screener="chat_message")

    async def _data_memory_recall(self, uid, text, limit=6, event=None):
        """从「记忆终端」（Astr_Amo_data）取回这个人的记忆。

        陪伴自己不存记忆：装了就只问它要，没装才退回外挂记忆插件。
        """
        mem = self._data_mem()
        if mem is None or not uid:
            return []
        recall = getattr(mem, "recall", None)
        if not callable(recall):
            return []
        scope = "private"
        group_id = ""
        try:
            if event is not None and not event.is_private_chat():
                scope = "group"
                group_id = str(event.get_group_id() or "")
        except Exception:
            pass
        try:
            rows = await recall(
                self._data_bot_id(), str(uid), str(text or ""),
                max(1, to_int(limit, 6)), scope, group_id,
            )
        except Exception as exc:
            logger.debug("[amo] 记忆终端召回失败: %s" % exc)
            return []
        items = []
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            content = re.sub(r"\s+", " ", str(row.get("content") or "")).strip()
            if len(content) < 2:
                continue
            importance = to_float(row.get("importance"), 0.5)
            items.append({
                "content": content[:500],
                "tier": 2 if importance >= 0.72 else (1 if importance >= 0.42 else 0),
                "kind": str(row.get("kind") or "fact"),
                "source": "amo_data",
                "memory_type": str(row.get("kind") or ""),
                "created_at": row.get("created_at", 0),
                "hits": 0,
                "expires_at": None,
            })
        return items

    @staticmethod
    def _data_platform_domains(query):
        text = str(query or "").lower()
        domains = []
        routes = (
            (("婚礼", "结婚", "婚姻", "恋爱", "伴侣", "丈夫", "妻子", "夫妻", "青梅竹马", "关系"), 
             ("life_history.relationships", "life_history.wedding")),
            (("学校", "小学", "中学", "高中", "大学", "老师", "同学", "同桌", "班主任", "校园", "留学", "御茶水", "专业", "读书", "入学", "毕业", "考试", "课程"),
             ("life_history.education",)),
            (("父母", "爸爸", "妈妈", "爷爷", "奶奶", "外公", "外婆", "亲戚", "亲属", "家人", "家庭", "家族", "村子", "老家"),
             ("life_history.family",)),
            (("日语", "语言", "阅读", "书", "兴趣", "技能", "爱好", "运动", "做饭"),
             ("life_history.skills", "life_history.interests")),
            (("公司", "集团", "创业", "创立", "产品", "软件", "读不舍手", "工作"),
             ("life_history.career", "life_history.product")),
            (("性格", "习惯", "语气", "怎么说话", "人格", "原则"),
             ("persona", "style")),
        )
        for keywords, targets in routes:
            if any(word in text for word in keywords):
                domains.extend(targets)
        return list(dict.fromkeys(domains))[:12]

    async def _data_platform_recall(self, uid, text, limit=6, event=None):
        """共享 PostgreSQL 长期记忆：本地记忆优先，远端只补充有来源的相关记录。"""
        try:
            from .knowledge import AmoDataGateway
            gateway = AmoDataGateway.from_env(logger=logger, timeout=1.2)
            if not gateway.enabled:
                return []
            # Fail closed: without a trustworthy message event, do not assume a private scope.
            if event is None:
                return []
            try:
                is_private = bool(event.is_private_chat())
                scope = "private" if is_private else "group"
                group_id = "" if is_private else str(event.get_group_id() or "")
            except Exception:
                return []
            if scope == "group" and not group_id:
                return []
            visibility = ["GROUP", "PUBLIC"] if scope == "group" else ["PUBLIC"]
            relationship_uid = str(os.environ.get("AMO_DATA_RELATIONSHIP_UID") or "").strip()
            if scope == "private" and relationship_uid and str(uid or "") == relationship_uid:
                visibility = ["PRIVATE", "RELATIONSHIP", "PUBLIC"]
            remote = await asyncio.wait_for(
                gateway.retrieve_context(
                    str(text or ""), domains=self._data_platform_domains(text),
                    scope_type=scope,
                    scope_entity_id=group_id if scope == "group" else str(uid or ""),
                    visibility=visibility,
                    limit=max(1, min(12, to_int(limit, 6))),
                    include_proposed=False,
                ),
                timeout=1.35,
            )
        except Exception as exc:
            logger.debug("[amo] 共享长期记忆召回失败（保留本地结果）: %s" % exc)
            return []

        items = []
        for row in remote.get("items") or []:
            if not isinstance(row, dict):
                continue
            body = re.sub(r"\s+", " ", str(row.get("body") or row.get("content") or "")).strip()
            if len(body) < 2:
                continue
            verification = str(row.get("verification") or "UNCONFIRMED").upper()
            importance = to_float(row.get("importance"), 0.7)
            items.append({
                "content": body[:700],
                "title": str(row.get("title") or "")[:120],
                "tier": 2 if verification in {"CONFIRMED_BY_USER", "OBSERVED"} or importance >= 0.8 else 1,
                "importance": importance,
                "kind": str(row.get("memory_type") or row.get("event_category") or "fact"),
                "source": "amo_data_platform",
                "status": str(row.get("status") or "active"),
                "verification": verification,
                "source_ref": str(row.get("source_ref") or ""),
                "life_stage": str(row.get("life_stage") or "UNKNOWN"),
                "life_track": str(row.get("life_track") or ""),
                "created_at": row.get("created_at", 0),
                "hits": 0,
                "expires_at": None,
            })
        return items

    def _normalize_memories(self, rows):
        """把各家插件返回的记忆统一成 {content, tier, name, kind, ...}。"""
        items = []
        for row in rows or []:
            if isinstance(row, dict):
                content = str(row.get("content") or row.get("memory") or "").strip()
                importance = to_float(row.get("importance"), 0.5)
                name = str(row.get("name") or row.get("who") or "").strip()
                kind = str(row.get("kind") or row.get("memory_type") or "fact")
                created_at = row.get("created_at", 0)
            else:
                memory = getattr(row, "memory", None) or row
                content = str(getattr(memory, "content", "") or "").strip()
                importance = to_float(getattr(memory, "importance", 0.5), 0.5)
                name = str(getattr(memory, "name", "") or "").strip()
                kind = str(getattr(memory, "memory_type", "") or "fact")
                created_at = getattr(memory, "created_at", 0)
            if len(content) < 2:
                continue
            items.append({
                "content": content[:500],
                "tier": 2 if importance >= 0.72 else (1 if importance >= 0.42 else 0),
                "importance": importance,
                "kind": kind,
                "name": name,
                "source": "hub",
                "created_at": created_at,
                "hits": 0,
                "expires_at": None,
            })
        return items

    def _memory_runtime(self):
        star = self

        class _Runtime:
            logger = logger

            @staticmethod
            def cfg(key, default=None):
                try:
                    data = star.config
                    if isinstance(data, dict):
                        return data.get(key, default)
                except Exception:
                    pass
                return default

            @staticmethod
            def bot_id():
                return star._data_bot_id()

            @staticmethod
            def get_plugin(names):
                # 内嵌记忆不是按 AstrBot 插件名注册的：按通用名字找不到时，
                # 必须退回 _data_plugin()（它还会试 self._embedded_data_plugin()），
                # 否则 MemoryHub 永远拿不到 provider，每轮都报「记忆来源 none」。
                wanted = {str(n).lower() for n in names}
                if wanted & {"astr_amo_data", "astrbot_plugin_amo_data", "astramodata"}:
                    plugin = star._data_plugin()
                    if plugin is not None:
                        return plugin
                return star._plugin_by_names(names)

            @staticmethod
            def normalize_memories(rows):
                return star._normalize_memories(rows)

        return _Runtime()

    async def _hydrate_recent(self, umo, limit=30):
        """从记忆终端把这个会话最近的话捞回内存，重启后也有上下文。"""
        umo = str(umo or "")
        if not umo:
            return
        if str(umo) in getattr(self, "_ctx_hydrated", set()):
            return
        rows = []
        hub = self._memory_hub()
        if hub is not None:
            try:
                rows = await hub.recent(umo, "", max(1, int(limit))) or []
            except Exception as exc:
                logger.debug("[amo] 能力层取上下文失败: %s" % exc)
                rows = []
        if not rows:
            mem = self._data_mem()
            lister = getattr(mem, "list_messages", None) if mem is not None else None
            if callable(lister):
                try:
                    rows = await lister(self._data_bot_id(), umo, max(1, int(limit))) or []
                except Exception as exc:
                    logger.debug("[amo] 从记忆终端取上下文失败: %s" % exc)
                    rows = []
        if not rows:
            try:
                rows = self.db.recent_messages(umo, max(1, int(limit)))
            except Exception:
                rows = []
        if not rows:
            return
        ordered = sorted(rows, key=lambda item: to_float(item.get("created_at"), 0))
        if hub is not None:
            try:
                hub.buffer.hydrate(umo, ordered[-self.CONTEXT_BUFFER_LIMIT:])
            except Exception:
                pass
        self._ctx_hydrated = getattr(self, "_ctx_hydrated", set())
        self._ctx_hydrated.add(str(umo))

    async def _recent_by_uid(self, uid, limit=20, umo=""):
        """取近聊：优先按会话，其次按 uid；都没有再退回缓冲/本地缓存。"""
        uid = str(uid or "")
        size = max(1, int(limit or 20))
        mem = self._data_mem()
        lister = getattr(mem, "list_messages", None) if mem is not None else None
        if callable(lister) and umo:
            # 按会话取：bot 行的 uid 是字面量 "bot"，按 uid 过滤会把她说的话全滤掉
            try:
                rows = await lister(self._data_bot_id(), str(umo), size) or []
            except Exception as exc:
                logger.debug("[amo] 读最近消息失败: %s" % exc)
                rows = []
            if rows:
                return sorted(rows, key=lambda item: to_float(item.get("created_at"), 0))[-size:]
        if callable(lister):
            try:
                rows = await lister(self._data_bot_id(), "", size, uid=uid) or []
            except Exception:
                rows = []
            if rows:
                return sorted(rows, key=lambda item: to_float(item.get("created_at"), 0))[-size:]
        merged = []
        hub = self._memory_hub()
        if hub is not None:
            try:
                merged = hub.buffer.by_uid(uid, size)
            except Exception:
                merged = []
        if merged:
            return sorted(merged, key=lambda item: to_float(item.get("created_at"), 0))[-size:]
        try:
            return self.db.messages_by_uid(uid, size)
        except Exception:
            return []

    async def _time_recall_context(self, event, uid):
        """按时间回看：他问"昨天下午/前天/上周三"时，去记忆终端取那段时间的聊天。"""
        if not self.cfg_bool("time_recall_enabled", True):
            return ""
        text = str(getattr(event, "message_str", "") or "")
        if not _looks_like_time_query(text):
            return ""
        mem = self._data_mem()
        if mem is None or not callable(getattr(mem, "recall_messages", None)):
            return ""
        try:
            umo = str(getattr(event, "unified_msg_origin", "") or "")
            # 配 0 / 负数时以前会「请求 4 条、只渲染 1 条」，两边都按同一档位收敛
            limit = max(1, min(40, self.cfg_int("time_recall_limit", 6)))
            result = await self._data_call(
                "recall_messages", self._data_bot_id(), query=text, umo=umo,
                uid=str(uid), limit=min(limit * 2, 40),
            )
        except Exception as exc:
            logger.debug("[amo] 时间回看失败: %s" % exc)
            return ""
        if not isinstance(result, dict):
            return ""
        messages = result.get("messages") or []
        label = str(result.get("label") or "")
        if not label:
            return ""
        return _render_time_block(label, messages, max_lines=max(1, int(limit)))

    def _embedded_data_plugin(self):
        """内嵌记忆：找不到独立记忆插件时，在进程内起一份。

        用的是同一个 Context、同一份 plugin_data/Astr_Amo_data/amo_data.db，
        对外接口（plugin.mem）与独立插件完全一致，所以上层代码不用改。
        """
        cached = getattr(self, "_embedded_data", None)
        if cached is not None:
            return cached
        if getattr(self, "_embedded_data_failed", False):
            return None
        try:
            from ..mem.mem_main import AmoDataPlugin as _EmbeddedData
        except Exception:
            try:
                from mem.mem_main import AmoDataPlugin as _EmbeddedData  # type: ignore
            except Exception as exc:
                self._embedded_data_failed = True
                logger.error("[amo] 内嵌记忆导入失败（记忆功能不可用）: %s" % exc)
                return None
        try:
            plugin = _EmbeddedData(self.context, self._embedded_data_config())
            self._embedded_data = plugin
            try:
                if getattr(plugin, "mem", None) is not None:
                    # 兄弟插件（影音/医疗/金融）找终端时要能拿到记忆门面
                    self.mem = plugin.mem
            except Exception:
                pass
            logger.debug("[amo] 内嵌记忆已启动（融合模式，%s）" % getattr(plugin, "db_path", ""))
            return plugin
        except Exception as exc:
            self._embedded_data_failed = True
            logger.error("[amo] 内嵌记忆启动失败（记忆功能不可用）: %s" % exc)
            return None


__all__ = [
    "MemoryOpsMixin",
]
