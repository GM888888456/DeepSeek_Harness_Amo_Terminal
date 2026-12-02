# -*- coding: utf-8 -*-
"""Output Sanitizer 第 6 层：角色前缀 / 角色对话泄漏。

只处理**行首结构前缀**：

    Assistant: 你好      → 你好
    assistant：\n你好    → 你好

不处理句子中间的引用：

    你刚刚说的“Assistant: 你好”让我想笑。   → 原样保留

如果一行行首出现「角色名 + 冒号」，并且整条消息里有两种以上角色交替
（User / Assistant、用户 / Amo …），那不是单纯的前缀污染，而是模型把
内部对话结构整段写出来了——判 ABNORMAL_ROLE_DIALOGUE，交给上层静默。
"""

from __future__ import annotations

import re

#: 行首角色词。长名字放前面，避免「晓沫」抢先匹配「晓辞沫」。
_ROLE_WORDS = (
    "internal_monologue",
    "system_prompt",
    "assistant",
    "chatgpt",
    "developer",
    "沈晓沫",
    "晓辞沫",
    "墨辞烟",
    "机器人",
    "用户",
    "对方",
    "提问者",
    "系统",
    "助手",
    "claude",
    "human",
    "system",
    "晓沫",
    "沫沫",
    "沫酱",
    "沫子",
    "阿墨",
    "amo",
    "bot",
    "gpt",
    "user",
    "ai",
)

_PREFIX_RE = re.compile(
    r"^[ \t]*(?:\*\*)?[ \t]*(%s)[ \t]*(?:\*\*)?[ \t]*[:：][ \t]*"
    % "|".join(re.escape(w) for w in _ROLE_WORDS),
    re.I,
)

_USER_ROLES = {"user", "human", "用户", "对方", "提问者"}
_SYSTEM_ROLES = {"system", "系统", "开发者", "developer", "instructions"}
#: 其余都算「她/模型这一侧」：assistant / ai / amo / 她自己的名字 / 机器人。


def _canonical(role):
    low = role.lower()
    if low in _USER_ROLES:
        return "user"
    if low in _SYSTEM_ROLES:
        return "system"
    return "assistant"


def strip_role_prefixes(text):
    """删行首角色前缀；返回 ``(text, info)``。

    ``info = {"prefixes": int, "roles": [...], "dialogue": bool}``。
    """
    s = str(text or "")
    kept = []
    roles = []
    removed = 0

    for line in s.split("\n"):
        m = _PREFIX_RE.match(line)
        if not m:
            kept.append(line)
            continue
        roles.append(_canonical(m.group(1)))
        removed += 1
        rest = line[m.end():]
        if rest.strip():
            kept.append(rest)
        # 只有前缀、没有内容：整行丢掉

    out = "\n".join(kept)
    dialogue = len(roles) >= 2 and len(set(roles)) >= 2
    return out, {"prefixes": removed, "roles": roles, "dialogue": dialogue}


__all__ = ["strip_role_prefixes"]
