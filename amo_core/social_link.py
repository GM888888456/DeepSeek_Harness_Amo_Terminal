# -*- coding: utf-8 -*-
"""社交身份与插件之间的接线（SocialLinkMixin）。

只做四件事：

1. 懒加载 amo_social.core.SocialCore（模块缺失/初始化失败都不影响主流程）；
2. 把身份库里的别名追加给 _taunt_names（不替换原判定）；
3. 身份变化时清掉 _taunt_names_cache 和 QQ 昵称缓存；
4. 每轮消息记一下 OneBot 客户端，心跳里做身份对账。
"""

from __future__ import annotations

import logging
import os

try:
    from astrbot.api import logger
except Exception:  # pragma: no cover
    logger = logging.getLogger("amo_terminal")


class SocialLinkMixin:
    # ---------- 加载 ----------
    def _social_core(self):
        core = getattr(self, "_social_core_instance", None)
        if core is not None:
            return core
        try:
            try:
                from ..amo_social.core import SocialCore
            except ImportError:
                from amo_social.core import SocialCore  # type: ignore
        except Exception as exc:
            logger.debug("[amo] 社交模块不可用（按无该功能继续）: %s" % exc)
            return None
        data_dir = ""
        try:
            data_dir = os.path.dirname(str(getattr(self.db, "path", "") or ""))
        except Exception:
            data_dir = ""
        try:
            core = SocialCore(self, data_dir=data_dir or None)
        except Exception as exc:
            logger.warning("[amo] 社交模块初始化失败（按无该功能继续）: %s" % exc)
            return None
        self._social_core_instance = core
        try:
            core.manager.on_change(self._social_on_identity_changed)
        except Exception:
            pass
        return core

    def _social_on_identity_changed(self, event):
        # 身份一变，所有按旧名字算出来的缓存立刻作废
        try:
            self._taunt_names_cache = None
        except Exception:
            pass
        try:
            self._self_nickname_uid = ""
        except Exception:
            pass
        logger.debug("[amo] 身份已变化：%s → %s（v%s）",
                     getattr(event, "old_nickname", ""), getattr(event, "new_nickname", ""),
                     getattr(event, "identity_version", ""))

    # ---------- 给受话判定用 ----------
    def _social_identity_names(self) -> list:
        core = self._social_core()
        if core is None:
            return []
        try:
            return core.identity_names()
        except Exception as exc:
            logger.debug("[amo] 取身份库别名失败: %s" % exc)
            return []

    # ---------- 上下文 ----------
    def _social_identity_line(self, uid, qq_nick, persona_name="", text="") -> str:
        core = self._social_core()
        if core is None:
            return ""
        return core.identity_line(uid, qq_nick, persona_name, text=text)

    def _social_avatar_line(self) -> str:
        """头像用太久了才给一行提示（不常驻，换完就消失）。"""
        try:
            core = self._social_core()
            if core is None:
                return ""
            days = core.avatar_age_days()
            try:
                limit = int(self.cfg_int("social_avatar_nudge_days", 21) or 21)
            except Exception:
                limit = 21
            if not days or days < max(1, limit):
                return ""
            return ("【你的头像】这张用了 %d 天了，想换就用 amo_set_my_avatar 换一张，"
                    "不用等他提。" % int(days))
        except Exception as exc:
            logger.debug("[amo] 头像提示失败: %s" % exc)
            return ""

    # ---------- 每条消息 ----------
    def _social_note_message(self, event):
        """记下 OneBot 客户端 + 自己 QQ 号；他明确让改名时丢后台执行。"""
        try:
            bot = getattr(event, "bot", None)
            if bot is not None:
                self._social_bot = bot
        except Exception:
            pass
        try:
            self_uid = str(event.get_self_id() or "")
            if self_uid:
                self._social_self_uid = self_uid
        except Exception:
            pass
        if not self.cfg_bool("social_user_rename", True):
            return False
        text = str(getattr(event, "message_str", "") or "")
        try:
            try:
                from .amo_social.identity.nickname_manager import parse_rename_request
            except ImportError:
                from amo_social.identity.nickname_manager import parse_rename_request  # type: ignore
        except Exception:
            return False
        name = parse_rename_request(text)
        if not name:
            return False
        try:
            sender = str(self._canonical_uid(event) or "")
        except Exception:
            sender = ""
        allowed = set(getattr(self, "admin_uids", set()) or set())
        try:
            allowed.update(str(v) for v in (self._lover_aliases() or {}).values())
        except Exception:
            pass
        if sender not in allowed:
            return False
        self._spawn(self._social_apply_user_rename(name))
        return True

    async def _social_apply_user_rename(self, name):
        core = self._social_core()
        if core is None:
            return
        try:
            result = await core.change_nickname(name, source="user_requested",
                                                reason="他在聊天里让我改的")
            logger.info("[amo] 他说改昵称 -> 「%s」：%s（%s）",
                        name, result.status, result.reason)
        except Exception as exc:
            logger.warning("[amo] 按他要求改昵称失败: %s" % exc)

    # ---------- 心跳 ----------
    async def _social_tick(self):
        core = self._social_core()
        if core is None:
            return
        try:
            result = await core.tick()
            if result.get("actions"):
                logger.debug("[amo] 身份对账：%s", ",".join(result.get("actions") or []))
        except Exception as exc:
            logger.debug("[amo] 身份对账失败: %s" % exc)
