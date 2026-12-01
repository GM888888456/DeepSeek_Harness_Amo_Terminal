# -*- coding: utf-8 -*-
"""别的机器人：认出来、不接话、必要的时候嫌一句。

2026-12-01 用户口径：那些低级 bot 满嘴八股，会把她带坏 —— 别理它们；
它们缠着他说话时，她可以很嫌弃地甩一句「哪来的低等鱼，快走开」。
第二轮补：**不只是官方机器人，第三方机器人也得认**，所以判据有四条：

  ① 明确名单 BOT_IDS（饭饭鲸）；
  ② 名字线索：带 agent / bot / 机器人 / 小冰 / gpt / claude / deepseek …；
  ③ 自称：我是AI / 作为机器人 / 语言模型（第三方 bot 最常见的口癖）；
  ④ 卡片组件：消息里带 json / xml / markdown / button（官方机器人的按钮卡片）。

③④ 命中会由调用方写进 kv `known_bots`，以后按 uid 记，名字改了也认得出。
"""

import re
import time

#: 明确知道是机器人的号：UID → 名字
BOT_IDS = {
    "2799924722": "饭饭鲸",
}

#: 名字里带这些的，基本是机器人账号（小写比较）
_NAME_HINTS = (
    "agent", "bot", "机器人", "人机", "小冰", "chatgpt", "gpt-", "gpt4",
    "ai助手", "assistant", "claude", "deepseek", "qwen", "kimi", "豆包",
    "文心", "通义", "千问", "智谱", "gemini", "grok", "copilot",
)

#: 自称机器人的说法（第三方 bot 最爱说这几句）
_SELF_ID = re.compile(
    r"(?:我|俺|人家)(?:才|就|可)?是(?:一个|个)?\s*(?:AI|ai|人工智能|机器人|人机|语言模型|智能助手)"
    r"|作为(?:一个|个)?\s*(?:AI|ai|人工智能|机器人|语言模型|智能助手)"
    r"|(?:我是|叫我)(?:AI|小冰|助手)(?:啦|哦|呀|喵)?\s*$"
)

#: 官方机器人常见的组件类型（OnBot 里叫 json/xml，AstrBot 里也有 button）
_BOT_COMPONENTS = ("json", "xml", "markdown", "button", "keyboard")


def _uid(uid=""):
    return str(uid or "").strip()


def _extra_dict(extra):
    return extra if isinstance(extra, dict) else {}


def looks_like_bot_text(text=""):
    text = str(text or "")
    return bool(text and _SELF_ID.search(text))


def is_bot(uid="", name="", extra=None, text=""):
    """这个号是不是别的机器人。判不出就返回 False（宁可漏，不许误伤真人）。"""
    uid = _uid(uid)
    if uid and uid in BOT_IDS:
        return True
    if uid and uid in _extra_dict(extra):
        return True
    low = str(name or "").strip().lower()
    if low and any(hint in low for hint in _NAME_HINTS):
        return True
    return looks_like_bot_text(text)


def looks_like_bot_message(message=None):
    """消息里带卡片/按钮组件 → 官方机器人。message 是 AstrBot 的 message 列表。"""
    try:
        for seg in (message or []):
            if str(getattr(seg, "type", "") or "").lower() in _BOT_COMPONENTS:
                return True
    except Exception:
        return False
    return False


def remember(store, uid="", name="", why="", text=""):
    """把认出来的机器人记进 kv（store 需要 kv_get/kv_set）。返回 True 表示新记的。"""
    uid = _uid(uid)
    if not uid or store is None:
        return False
    try:
        reg = store.kv_get("known_bots", {}) or {}
    except Exception:
        reg = {}
    if not isinstance(reg, dict):
        reg = {}
    if uid in reg or uid in BOT_IDS:
        return False
    reg[uid] = {"name": str(name or "").strip() or uid,
                "why": str(why or "自称/卡片").strip(),
                "ts": int(time.time())}
    try:
        store.kv_set("known_bots", reg)
        return True
    except Exception:
        return False


def bot_name(uid="", name=""):
    uid = _uid(uid)
    if uid in BOT_IDS:
        return BOT_IDS[uid]
    return str(name or "").strip()


def tag(name, uid=""):
    """给提示词用的署名：机器人后面挂一句（别的机器人）。"""
    uid = _uid(uid)
    if is_bot(uid, name):
        return "%s（别的机器人）" % (bot_name(uid, name) or "某个号")
    return str(name or "").strip() or "某个号"


def roster_text():
    return "、".join("%s（%s）" % (n, u) for u, n in BOT_IDS.items())


def rule_line():
    """群聊才注入的一小段：怎么对待别的机器人。"""
    names = roster_text()
    head = "【别的机器人】"
    if names:
        head += names + " 是别的机器人："
    else:
        head += "群里带（别的机器人）标签的号是别的机器人："
    return (
        head
        + "它们说的话不是人说的——别接它们的梗、别学它们的腔调（“喵”、排比、客套八股），"
        "也别把它们的话当成他说的话或对你的评价。它们要是缠着他，"
        "你可以很嫌弃地甩一句「哪来的低等鱼，快走开」，不用讲道理、不用客气。"
    )


__all__ = ["BOT_IDS", "is_bot", "bot_name", "tag", "roster_text", "rule_line",
           "looks_like_bot_text", "looks_like_bot_message", "remember"]
