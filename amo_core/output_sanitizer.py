# -*- coding: utf-8 -*-
"""output_sanitizer.py —— LLM 出口清洗（极简版，2026-12-01）

按最新口径：出口只做「格式/显式标记」的清理，不再用语义正则猜
「模型是不是在想」「该不该回」「是不是在叫 Amo」。

保留三件事：
1. API 原生 reasoning 字段隔离：reasoning_content / reasoning / thinking
   不进入上下文、不拼进正文。
2. 显式思维链标签：<think> <analysis> <reasoning> <reflection> …
3. 极窄的成段推理兜底：只认「我需要/我应该/首先/其次/因此… + 分析/判断/决定/
   回复用户」这种明确前缀；命中后只删这些行，或提取「最终回答：」后面的正文。

不保留：
- 睡觉 / 群聊 / 插嘴 / 回应 / 回复 / 上班 / 忙 等词表；
- 「谁在跟谁说话」的语义判断；
- 任何回复决策（该不该回、要不要插话）。

判不准一律放行；出口闸门的默认是放行，不能把她变哑。
"""

from __future__ import annotations

import re

# ---------------------------------------------------------------------------
# 1) API 原生 reasoning 字段
# ---------------------------------------------------------------------------

_REASONING_ATTRS = ("reasoning_content", "reasoning", "thinking")


def clear_reasoning_fields(resp):
    """清空 provider 返回对象上的 reasoning 字段，返回被清掉的字段名。"""
    cleared = []
    if resp is None:
        return cleared
    for attr in _REASONING_ATTRS:
        try:
            value = getattr(resp, attr, None)
        except Exception:
            continue
        if isinstance(value, str) and value.strip():
            cleared.append(attr)
        try:
            setattr(resp, attr, "" if attr == "thinking" else None)
        except Exception:
            pass
    return cleared


def strip_reasoning_from_contexts(contexts):
    """从送模型的 contexts 里删掉 reasoning 字段；返回删掉的条数。"""
    hits = 0
    if not isinstance(contexts, list):
        return hits
    for msg in contexts:
        if not isinstance(msg, dict):
            continue
        for key in ("reasoning_content", "reasoning", "reasoning_signature"):
            if key in msg:
                msg.pop(key, None)
                hits += 1
        content = msg.get("content")
        if isinstance(content, list):
            for part in content:
                if not isinstance(part, dict):
                    continue
                for key in ("reasoning_content", "reasoning", "reasoning_signature"):
                    if key in part:
                        part.pop(key, None)
                        hits += 1
    return hits


# ---------------------------------------------------------------------------
# 2) 明确的思维链标签
# ---------------------------------------------------------------------------

_TAG_NAMES = (
    "think", "thinking", "thought", "analysis", "reasoning", "reflection",
    "scratchpad", "inner", "internal", "deliberation", "cot",
)
_BLOCK_RES = [
    re.compile(r"<%s\b[^>]*>.*?</%s\s*>" % (tag, tag), re.S | re.I)
    for tag in _TAG_NAMES
]
_ANY_CLOSE_RE = re.compile(r"</(?:%s)\s*>" % "|".join(_TAG_NAMES), re.I)
_ANY_OPEN_RE = re.compile(r"<(?:%s)\b[^>]*>" % "|".join(_TAG_NAMES), re.I)


def strip_reasoning_tags(text):
    """删除明确的思维链标签；返回 (正文, 命中说明)。"""
    hits = []
    out = str(text or "")
    for rx in _BLOCK_RES:
        if rx.search(out):
            out = rx.sub("", out)
            hits.append("思维标签")
    closed = _ANY_CLOSE_RE.sub("", out)
    if closed != out:
        hits.append("残留标签")
        out = closed
    m = _ANY_OPEN_RE.search(out)
    if m:
        hits.append("未闭合思维标签")
        out = out[:m.start()]
    return out, hits


# ---------------------------------------------------------------------------
# 3) 极窄兜底：只认「成段推理的明确开头」
#    这是关键词表，不是语义分类器；命中一行只删这一行。
# ---------------------------------------------------------------------------

_META_PREFIX_RE = re.compile(
    r"^(?:让我|我来)(?:先)?(?:分析|判断|想想|看看|理一理)"
    r"|^(?:我需要|我应该|接下来我|首先|其次|然后|因此|所以我)"
    r".{0,80}"
    r"(?:分析|判断|考虑|决定|策略|回复用户|生成回复)",
    re.I | re.S,
)

#: 只有成段推理里同时出现「用户/消息/回复/是否…」这类元对象，才认为它是在讲
#: 「怎么处理这条消息」，而不是普通地说「因此我决定不去了」。
_META_OBJECT_RE = re.compile(
    r"用户|对方|消息|回复|策略|这句|这条|是否|该不该|要不要|怎么回|状态|意图"
)

#: 文末出现这些标记时，只保留标记后的正文（模型把答案写在推理后面）。
_FINAL_RE = re.compile(
    r"^(?:最终回答|最终回复|最终决定|所以回复|回答|回复)\s*[:：]\s*(.+)$"
)


def looks_like_meta_reasoning(text):
    """整段是否含明确成段推理开头（极窄判定）。"""
    for line in str(text or "").split("\n"):
        body = line.strip()
        if _META_PREFIX_RE.search(body) and _META_OBJECT_RE.search(body):
            return True
    return False


def _extract_final_reply(lines):
    for idx in range(len(lines) - 1, -1, -1):
        m = _FINAL_RE.match(lines[idx].strip())
        if m and m.group(1).strip():
            return [m.group(1).strip()], True
    return lines, False


def sanitize_reply(text, *, group=True):
    """LLM 输出 → 可发送文本；只清洗，不决定要不要回复。

    返回 ``(clean_text, info)``。``blocked`` 只表示清完没有正文可发，
    不是「这轮不该回」。
    """
    raw = str(text or "")
    if not raw.strip():
        return raw, {"hits": [], "removed_lines": 0, "blocked": False, "fallback": False}

    body, hits = strip_reasoning_tags(raw)
    lines = body.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    lines, extracted = _extract_final_reply(lines)
    if extracted:
        hits.append("提取最终回复")

    kept = []
    removed = 0
    for line in lines:
        s = line.strip()
        if not s:
            kept.append("")
            continue
        if _META_PREFIX_RE.search(s) and _META_OBJECT_RE.search(s):
            hits.append("成段推理")
            removed += 1
            continue
        kept.append(s)

    clean = re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()
    if not clean:
        return "", {
            "hits": sorted(set(hits)),
            "removed_lines": removed,
            "blocked": True,
            "fallback": False,
        }
    return clean, {
        "hits": sorted(set(hits)),
        "removed_lines": removed,
        "blocked": False,
        "fallback": False,
    }


__all__ = [
    "sanitize_reply",
    "clear_reasoning_fields",
    "strip_reasoning_from_contexts",
    "strip_reasoning_tags",
    "looks_like_meta_reasoning",
]
