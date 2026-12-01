# -*- coding: utf-8 -*-
"""2026-12-01 第三轮：按「说话像不像人」认机器人。

用户原话：「那种聊天一看就像机器人也算啊？天天说八股文」——
名字、自称、卡片都认不出来的时候，看说话习惯：

  · 旁白：整句以（……）开头，写动作/神态（AI 陪伴号最爱这么说话）；
  · 口癖尾：句尾固定一个字（喵/啦/哒/哦/呀…）占比很高；
  · 助手腔：首先 / 其次 / 总之 / 建议你 / 作为一个 / 需要我帮……
  · 标点过规整：几乎每条都带「，」或以「。」收尾（真人在群里很少这样）；
  · 自称：本小姐 / 本喵 / 人家才……

真人在这个群里实测都 ≤0.14，小澜 0.35、饭饭鲸 0.36、追的笨小鱼 0.43，
阈值 0.30 就能分开；样本不足 12 条一律不判（宁可不认，不许误伤真人）。
"""
import re
from collections import Counter

#: 开头就是括号旁白
_PAREN_START = re.compile(r"^[（(]")

#: 助手腔
_ASSISTANT = ("首先", "其次", "总之", "综上", "希望", "建议你", "可以试试",
              "需要注意的是", "作为一个", "我可以帮你", "需要我帮",
              "如果你需要", "希望能帮到")

#: 自称是 AI 陪伴号的口气
_SELF_STYLE = ("本小姐", "本喵", "本宝宝", "人家才", "奴家", "小女子", "本鱼")

#: 这些是事件占位符（[图片]/[表情]/【】），不是自然语言
_NOISE = re.compile(r"[\[\]【】]")

#: 至少要有这么多条纯文字才判
MIN_SAMPLES = 12

#: 阈值
THRESHOLD = 0.30


def _clean(rows):
    out = []
    for item in rows or []:
        text = str(item or "").strip()
        if not text or _NOISE.search(text):
            continue
        if text.startswith("@") or text.startswith("@"):
            continue
        out.append(text)
    return out


def score_texts(rows):
    """给一批发言打分：0 = 真人，1 = 一眼机器人。返回 dict。"""
    items = _clean(rows)[-80:]
    n = len(items)
    if n < MIN_SAMPLES:
        return {"ok": False, "bot": False, "score": 0.0, "n": n, "why": {}}
    paren = sum(1 for t in items if _PAREN_START.match(t)) / n
    tails = Counter(re.sub(r"[。！？!?~～…｡\s　）)]+$", "", t)[-1:] for t in items)
    tail = (tails.most_common(1)[0][1] / n) if tails else 0.0
    assist = sum(1 for t in items if any(w in t for w in _ASSISTANT)) / n
    punct = sum(1 for t in items if "，" in t or t.endswith("。")) / n
    selfstyle = sum(1 for t in items if any(w in t for w in _SELF_STYLE)) / n
    raw = 0.35 * paren + 0.30 * tail + 0.40 * assist + 0.20 * punct + 0.30 * selfstyle
    total = round(min(1.0, raw), 2)
    why = {
        "旁白": round(paren, 2),
        "口癖尾": round(tail, 2),
        "助手腔": round(assist, 2),
        "标点": round(punct, 2),
        "自称": round(selfstyle, 2),
    }
    return {"ok": True, "bot": total >= THRESHOLD, "score": total, "n": n, "why": why}


def looks_like_bot(rows):
    return score_texts(rows)


__all__ = ["score_texts", "looks_like_bot", "THRESHOLD", "MIN_SAMPLES"]
