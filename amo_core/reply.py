# -*- coding: utf-8 -*-
"""Amo 终端 · 回复组装（ReplyMixin）

从 main.py 的 HumanCorePlugin 整块搬出来的方法，方法体逐行未改。
由 HumanCorePlugin(..., ReplyMixin, Star) 混入，self.* 照旧可用。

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
try:
    from .core_rules import core_parts as _core_parts
except ImportError:  # pragma: no cover
    from core_rules import core_parts as _core_parts  # type: ignore
try:
    from .emotion_interpreter import EmotionInterpreter
except ImportError:
    try:
        from emotion_interpreter import EmotionInterpreter
    except Exception:
        EmotionInterpreter = None

# 2026-11-30：导入上下文预算器
try:
    from .context_budget import ContextBudget
except ImportError:
    try:
        from context_budget import ContextBudget  # type: ignore
    except Exception:
        ContextBudget = None

STYLE_HINTS = {
    "soft": "整体语气温柔、软一点。",
    "cool": "整体语气清淡、克制一点。",
    "lively": "整体语气活泼、有精神。",
    "mature": "整体语气成熟、稳一点。",
}


def attach_quote_to_segment(chain, quote_id, idx):
    """多段回复：引用只挂第 1 段，后面几条不挂（真人不会句句引用）。

    2026-12-04 生产热修（用户口径：群聊引用接回来、私聊不引用）的落点。
    返回 True 表示这次往链首插了 Comp.Reply；链构造异常交给调用方兜。
    """
    if not quote_id or idx != 0:
        return False
    chain.insert(0, Comp.Reply(id=str(quote_id)))
    return True


def attach_quote_to_chain(chain, quote_id):
    """单段回复：引用挂在 result.chain 链首；链里已有引用就不重复挂。"""
    if not quote_id:
        return False
    if any(isinstance(comp, Comp.Reply) for comp in chain):
        return False
    chain.insert(0, Comp.Reply(id=str(quote_id)))
    return True


class ReplyMixin:

    def _ledger_path(self):
        """注入账本放插件数据目录，和人格档案缓存同级。"""
        try:
            archive_path = self.llm._archive_path()
        except Exception:
            archive_path = ""
        if not archive_path:
            return ""
        import os as _os
        return _os.path.join(_os.path.dirname(archive_path), "turn_ledger.jsonl")

    async def _compose_reply(self, event, text, snap, profile, memories, memory_text, group, note=""):
        logger.info("[amo] _compose_reply 被调用了，text=%s..." % (text[:30] if text else ""))
        umo = event.unified_msg_origin
        uid = self._canonical_uid(event)
        name = profile.get("alias") or profile.get("name") or event.get_sender_name() or "对方"
        relation = profile.get("relation", "普通")
        persona = await self.llm.persona(umo)
        world = self.state.worldview_text()
        asked_activity = bool(re.search(
            r"(你在干嘛|在干嘛|干嘛呢|干什么呢|你在哪|在哪呢|吃了吗|吃没吃|吃了没|忙吗|忙不忙"
            r"|在忙什么|上班吗|在上班|下班了吗|今天干嘛|做什么呢|干啥呢)",
            text or "",
        ))
        state_text = self.state.prompt_text(snap, with_activity=asked_activity)
        # 融合内分泌生理摘要
        physio_snap = snap.get("physiology") or {}
        physiology_text = ""
        if hasattr(self.state, "physiology") and self.state.physiology is not None:
            try:
                physiology_text = self.state.physiology.prompt_summary(physio_snap)
            except Exception as exc:
                logger.debug("[amo] 生理摘要生成降级: %s" % exc)
        if not physiology_text:
            physiology_text = "身体状态良好，精力充沛。\n无明显疾病。"
        tone = self._tone_with_continuity(umo, self.state.tone_text(snap, relation))
        style = STYLE_HINTS.get(self.cfg_str("reply_style", "soft"), "")
        consult = bool(re.search(r"(怎么|如何|为什么|步骤|怎么办|该怎么做|教程|方法|建议|教我|能不能|是什么|该不该|可不可以)", text or ""))
        self_name, self_uid, self_qq_nick, self_display = await self._self_identity(event)
        sender_nick = str(event.get_sender_name() or profile.get("name") or uid).strip()
        plat = self._platform_label(self._platform_of(event))
        recent = self._recent(umo, 10)
        lines = []
        current_uid = self._canonical_uid(event)
        current_place = str((snap.get("activity") or {}).get("place") or "")
        for item in recent:
            content = str(item.get("content") or "")
            role = str(item.get("role") or "")
            item_uid = str(item.get("uid") or "")
            # 当前明明在家/公司时，不把历史里“酒店/开车/逛景区”的旧幻觉再喂回模型。
            if (
                role != "user"
                and current_place in ("家", "公司", "工位")
                and not self.state._state_on_trip()
                and re.search(r"(酒店|咖啡店|咖啡|开着车|在开车|逛完|旅游|景区)", content)
            ):
                continue
            if role == "user":
                if item_uid and item_uid != current_uid:
                    who = (str(item.get("name") or "群友") + "（另一位群友）")
                else:
                    who = sender_nick or name
            else:
                # 她自己的话用角色本名标：谁说的写死，不给模型留推断空间
                who = self_name
            lines.append(who + "：" + truncate(content, 100))
        transcript = "\n".join(lines[-8:])
        # 身份/关系是事实；行为规则只从 core_rules 取一份（2026-12-01）
        system_parts = [
            persona,
            "【身份】本名 " + self_name + "，QQ昵称 " + self_qq_nick
            + "，群名片 " + self_display + "，UID " + (self_uid or "未知")
            + "；同名同昵称也按 UID 分（你 " + (self_uid or "未知") + "，对方 " + uid + "）。",
            "【对方】" + plat + " 昵称：" + sender_nick + "；UID：" + uid + "；你平时称呼：" + name,
            "【关系】你和" + name + "的关系是「" + relation + "」。",
            *_core_parts(
                name=self_name,
                call_name=self._call_name_of_him(profile.get("alias")),
                pet_names=self._pet_names_of_me(uid),
                group=bool(group),
                sender=sender_nick,
                his_name=(min(self._lover_name_tiers()[0], key=len)
                          if (group and self._lover_name_tiers()[0]) else ""),
                his_call="、".join(self._lover_name_tiers()[1]) if group else "",
            ),
        ]
        if world and not str(world).startswith("还没有生成"):
            system_parts.append("【世界观】\n" + str(world))
        if state_text:
            system_parts.append("【此刻状态】" + str(state_text).replace("\n", "；"))
        if physiology_text:
            system_parts.append("【身体状态】" + str(physiology_text).replace("\n", "；"))
        outfit = str((snap.get("activity") or {}).get("outfit") or "").strip()
        if outfit:
            try:
                colors = str(self.state._outfit_colors(outfit) or "")
            except Exception:
                colors = ""
            system_parts.append(
                "【穿戴事实】你现在身上就是这套：" + outfit + "。"
                + (("这套的颜色是：" + colors + "。") if colors else "")
                + "说衣服、袜子颜色时只能按这套说，不许换成别的颜色。"
            )
        if tone or style:
            system_parts.append("【语气】" + (tone or "") + " " + (style or ""))
        if group:
            roster_text = self._group_roster_text(
                umo, uid, 6 if self.cfg_str("context_style", "lean").strip().lower() == "lean" else 8
            )
            if roster_text:
                system_parts.append(
                    "【群里的人】（按 UID 认人，同名不同号不是一个人）\n" + roster_text
                )
            system_parts.append("【怎么回】" + self._group_reply_guide(relation, name))
        if consult:
            system_parts.append("【回答方式】咨询/步骤类问题：先给结论，2-3 句，口语。")
        if relation == "相恋":
            # 2026-11-23：按怒气分档授权，见 hostility.lover_anger_hint()。
            try:
                try:
                    from .hostility import lover_anger_hint as _anger_hint
                except Exception:
                    from hostility import lover_anger_hint as _anger_hint  # type: ignore
                _mood_line = _anger_hint(snap.get("feel_rel") or {})
            except Exception as _mood_exc:
                logger.debug("[amo] 恋人情绪分级失败: %s" % _mood_exc)
                _mood_line = ""
            if _mood_line:
                system_parts.append(_mood_line)
        if getattr(event, "amo_impersonation", False):
            system_parts.append("【冒充警告】当前 UID 不是你的恋人，却在冒充/使用恋人称呼；直接拆穿/怼回去，不要用恋人语气。")
        if self._recent_bot_initiated(umo):
            system_parts.append("【你主动发起】你刚主动给ta发过消息，ta现在回复你；不要说自己被吵醒/被打扰，正常接话。")
        if re.search(r"(记住|以后喊|以后叫|喊他|喊她|叫他|叫她|称呼他|称呼她)", text or ""):
            system_parts.append(
                "【识人回应】这是让你记称呼，自然答应一句就好，例如“好，我记住了，这是你朋友吗”。"
            )
        if relation == "相恋":
            system_parts.append("你可以亲昵、撒娇、用昵称。")
        if bool(re.search(r"(?<![a-z])ai(?![a-z])", (text or "").lower())) or any(word in (text or "").lower() for word in ("机器人", "人机", "人工智能", "不是真人", "程序")):
            system_parts.append(
                "【身份质疑】先判断对方是不是在说你/叫你/试探你；是的话直接回怼，不要承认；"
                "如果只是在聊其他机器人或普通话题，就正常聊，不要抢着认领。"
            )
        if self._disturb_active(umo):
            relation_now = profile.get("relation", "普通")
            if relation_now in ("相恋", "熟识"):
                system_parts.append(
                    "【被打扰】你刚被吵醒/上班被打扰，对亲近的人会抱怨、撒娇，说“困死了/别闹”，不是真翻脸。"
                )
            else:
                system_parts.append(
                    "【被打扰】你刚被吵醒/上班被打扰，对不熟的人直接怼，比如“神经吧？都不睡觉/上班吗？”，语气冲但不要人身攻击。"
                )
        if self._depressed_active(uid):
            system_parts.append(
                "【低落】你最近主动找对方多次都没得到回应，很抑郁、委屈，需要哄；"
                "回复冷淡低落，可以说“你是不是不想理我”。"
            )
        relation_network = self._relation_network_text(uid)
        if relation_network:
            system_parts.append("【关系网】\n" + relation_network)
        if memory_text:
            system_parts.append("【关于" + name + "的记忆】\n" + memory_text)
        if note:
            # 延迟补话的说明放在系统侧，不能混进“对方刚刚说”里
            system_parts.append("【这次的情况】" + note)
        # 预算：系统提示与动态上下文共用同一个 ContextBudget（超出逐层裁）
        budget = None
        try:
            budget = self._budget_for(umo)
        except Exception:
            try:
                budget = ContextBudget() if ContextBudget is not None else None
            except Exception:
                budget = None
        if budget is not None:
            try:
                system_parts, audit = budget.fit(system_parts)
                transcript = budget.trim_text(transcript, "dialogue")
                logger.info("[amo] %s" % audit)
            except Exception as exc:
                logger.debug("[amo] 系统提示预算失败，按原文发送: %s" % exc)
        system = "\n\n".join(system_parts)
        # 每轮注入账本：分区块 + 重复规则统计（重复规则应恒为 0）
        try:
            try:
                from .turn_ledger import TurnLedger
            except ImportError:
                from turn_ledger import TurnLedger  # type: ignore
            ledger = TurnLedger(self._ledger_path())
            ledger.add_layers(system_parts)
            ledger.log(logger, umo=umo, extra=ledger.duplicate_extra(system_parts))
        except Exception as exc:
            logger.debug("[amo] 注入账本失败: %s" % exc)
        if group:
            prompt = (
                "以下是群聊最近的对话：\n" + transcript + "\n\n"
                + name + "刚刚说：" + text + "\n"
                "群里正在聊天，你决定插一句，1-2 句。"
            )
        else:
            prompt = (
                "以下是你们最近的私聊：\n" + transcript + "\n\n"
                + name + "刚刚说：" + text + "\n"
                "以你自己的身份自然回应。"
            )
        try:
            getattr(self, "_turn_budgets", {}).pop(umo, None)
        except Exception:
            pass
        reply = await self.llm.chat(
            umo, system, prompt, limit=self.cfg_int("max_reply_chars", 220)
        )
        if reply:
            reply = self._trim_reply(reply)
            _act = snap.get("activity") or {}
            reply = self._guard_self_location(reply, _act.get("place"))
            try:
                reply = self._guard_driver_fact(reply, _act)
            except Exception:
                pass
        return reply

    async def _incoming_self_lines(self, req) -> str:
        """他发来的图片：先认人，再把事实给她。返回要注入的一段（可能为空）。"""
        star = self._self_face_plugin()
        if star is None:
            return ""
        urls = list(getattr(req, "image_urls", None) or [])
        if not urls:
            return ""
        hits = []
        for source in urls[:4]:
            try:
                row = await asyncio.to_thread(star.self_face_match, source)
            except Exception as exc:
                logger.debug("[amo] 自我形象比对异常: %s" % exc)
                row = {}
            if isinstance(row, dict) and row:
                hits.append(row)
        lines = []
        getter = getattr(star, "self_face_identity", None)
        if callable(getter):
            try:
                lines.append(str(getter() or ""))
            except Exception:
                pass
        if hits:
            build = getattr(star, "self_face_remember", None)
            for row in hits:
                text = ""
                if callable(build):
                    try:
                        text = str(build(row) or "")
                    except Exception:
                        text = ""
                if text:
                    lines.append(text)
                logger.debug("[amo] 认出他发来的照片是自己的：%s %s"
                            % (row.get("date"), row.get("outfit") or ""))
                if not self.cfg_bool("self_face_memory", True):
                    continue
                try:
                    uid = self._primary_uid()
                    if uid:
                        # 事件记忆（会淡）：长相本身靠永久事实和档案，不靠这条
                        await self._write_memory_checked(
                            uid,
                            "【他发回来了】他把 %s 拍的那张%s发回来给我看，我一眼认出那是我自己。"
                            % (row.get("date") or "以前", row.get("label") or "照片"),
                            kind="event", tier=0)
                except Exception as exc:
                    logger.debug("[amo] 认人记忆写入失败: %s" % exc)
        else:
            lines.append(
                "【认人】他这轮发了图片。先看清画面里的人是不是你自己（长相见上一条事实）："
                "是你，就当成「他把我拍的照片发回来」自然反应（认自己不用犹豫，"
                "也别说「快认不出来了 / 差点没认出来」）；不是你，再按别人来聊。"
                "不要问「这是谁」。「前置摄像头/镜像」这类细节别较真。"
            )
            recent = getattr(star, "self_face_recent", None)
            if callable(recent):
                try:
                    rows = recent(4) or []
                except Exception:
                    rows = []
                if rows:
                    bits = []
                    for row in rows:
                        if not isinstance(row, dict):
                            continue
                        one = str(row.get("date") or "")
                        if row.get("age"):
                            one += "（" + str(row.get("age")) + "）"
                        if row.get("outfit"):
                            one += " 穿" + str(row.get("outfit"))
                        if row.get("place"):
                            one += "（" + str(row.get("place")) + "）"
                        if one:
                            bits.append(one)
                    if bits:
                        lines.append("【你最近拍过的】" + "；".join(bits)
                                     + "。这些都不旧；画面和其中某一张对得上，那就是你自己那张。")
        lines = [line.strip() for line in lines if line and line.strip()]
        return ("\n" + "\n".join(lines)) if lines else ""


__all__ = [
    "STYLE_HINTS",
    "ReplyMixin",
    "attach_quote_to_segment",
    "attach_quote_to_chain",
]
