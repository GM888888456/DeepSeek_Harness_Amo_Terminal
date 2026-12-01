# -*- coding: utf-8 -*-
"""别的机器人：认出来、不接话、必要的时候嫌一句。

2026-12-01 用户口径：那些低级 bot 满嘴八股，会把她带坏 —— 别理它们；
它们缠着他说话时，她可以很嫌弃地甩一句「哪来的低等鱼，快走开」。

名单只有两个来源，不猜账号：
  · BOT_IDS：明确知道的（饭饭鲸）；以后加人只改这里；
  · 名字线索：带 agent / bot / 机器人 / 小冰 / chatgpt 这类字样的账号。
"""

#: 明确知道是机器人的号：UID → 名字
BOT_IDS = {
    "2799924722": "饭饭鲸",
}

#: 名字里带这些的，基本是机器人账号（小写比较）
_NAME_HINTS = ("agent", "bot", "机器人", "小冰", "chatgpt", "gpt-", "gpt4", "ai助手")


def is_bot(uid="", name=""):
    """这个号是不是别的机器人。uid 认不出时只按名字线索判。"""
    uid = str(uid or "").strip()
    if uid and uid in BOT_IDS:
        return True
    low = str(name or "").strip().lower()
    if not low:
        return False
    return any(hint in low for hint in _NAME_HINTS)


def bot_name(uid="", name=""):
    uid = str(uid or "").strip()
    return BOT_IDS.get(uid) or str(name or "").strip()


def tag(name, uid=""):
    """给提示词用的署名：机器人后面挂一句（别的机器人）。"""
    name = str(name or "").strip() or "某个号"
    return ("%s（别的机器人）" % name) if is_bot(uid, name) else name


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


__all__ = ["BOT_IDS", "is_bot", "bot_name", "tag", "roster_text", "rule_line"]
