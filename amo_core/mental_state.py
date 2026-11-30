# -*- coding: utf-8 -*-
"""Amo 终端 · 心相状态机（AMSM: Amo Mental State Machine）

为什么要有这个模块
------------------
七情六欲是「十几个裸数字」：每轮对话都要把它们整段塞给模型，让它自己重新
解释一遍"我现在是什么心情"。代价是 token 高、口径不稳、还会自相矛盾。

这里换成「有限状态 + 连续量 + 迁移规则」：

* **离散情绪**：只在 8 个状态之间迁移（平静/愉悦/兴奋/低落/烦躁/紧张/依恋/疏离），
  迁移要过门槛、有最小停留时间（迟滞），一句话不会让她来回跳；
* **连续量**：只保留真正影响说话方式的几层——驱动力、关系、生理、关注点；
* **趋势**：每个连续量带 ↑/→/↓，用快慢两条指数均线比较得出；
* **输出**：给模型的是一两句**结论**，不是内部状态对象；
* **自维护**：状态自己随时间衰减、自己落库，模型不需要（也不允许）直接改。

对外接口
--------
    ms = MentalState(store)      # store 需要 kv_get(key, default) / kv_set(key, value)
    ms.load()
    ms.tick()                    # 按时间衰减 + 更新趋势
    ms.observe_legacy(feel)      # 用现有七情六欲读数校准连续量（兼容层，只读）
    ms.apply("被夸", weight=1.8)  # 事件冲击
    ms.set_focus("等他下班", ttl=3600)
    ms.summary()                 # 给模型的 1~2 行（≤ 90 字）
    ms.snapshot()                # 给面板的完整状态
"""

from __future__ import annotations

import hashlib
import json
import math
import time

try:
    from astrbot.api import logger
except Exception:  # pragma: no cover
    import logging

    logger = logging.getLogger("amo_terminal")


KV_KEY = "mental_state"
VERSION = 1

# --------------------------------------------------------------------------
# 离散情绪状态
# --------------------------------------------------------------------------
CALM = "平静"
CHEERFUL = "愉悦"
EXCITED = "兴奋"
DOWN = "低落"
IRRITATED = "烦躁"
TENSE = "紧张"
CLINGY = "依恋"
DISTANT = "疏离"

EMOTION_STATES = (CALM, CHEERFUL, EXCITED, DOWN, IRRITATED, TENSE, CLINGY, DISTANT)

#: 强度 → 中文（给提示词用的结论，不给数字）
INTENSITY_WORDS = ((0.72, "很"), (0.55, "挺"), (0.38, "有点"), (0.0, ""))

#: 迁入门槛：新状态的分数要高出当前状态这么多才换（迟滞）
SWITCH_MARGIN = 0.12
#: 最小停留时间（秒）：情绪不会一秒一换
MIN_DWELL = 90.0
#: 分数差到这个程度，「停留期」也挡不住（强刺激当场翻脸）
STRONG_BREAK = 0.35
#: 强度低于它、且该回平静时，直接退场
RELEASE_INTENSITY = 0.34
#: 情绪强度自然回落的目标（不是 0：平静也是一种有强度的状态）
INTENSITY_FLOOR = 0.30
#: 强度回落半衰期（秒）
INTENSITY_HALF_LIFE = 900.0

#: 驱动力基准（安静时的底噪）
DRIVE_BASE = 0.30
#: 驱动力回落半衰期（秒）：想被抱这件事过一小时就淡了，但不会归零
DRIVE_HALF_LIFE = 2400.0

#: 趋势判定的死区：差值小于它就算「平稳」，避免对着噪声抖
TREND_DEADBAND = 0.05
#: 慢线权重（越大越迟钝）
EWMA_SLOW = 0.12
#: 快线权重
EWMA_FAST = 0.45

#: 关系阶段推进表
RELATION_STAGES = ("陌生", "熟悉", "亲近", "依恋")

# --------------------------------------------------------------------------
# 事件冲击表
# --------------------------------------------------------------------------
#: 每个事件 → 受影响的量以及推多少（0~1 刻度上的增量）。
#: 只写「说得清、可复现」的事件；含糊的场景让上层用 weight 缩放即可。
IMPACTS = {
    # 关系/亲近
    "被夸": {"valence": 0.10, "joy": 0.10, "attachment": 0.05, "drive.proximity": 0.06},
    "被关心": {"valence": 0.09, "attachment": 0.09, "stress": -0.06, "drive.proximity": 0.10},
    "被想念": {"valence": 0.10, "attachment": 0.12, "drive.proximity": 0.12},
    "撒娇": {"valence": 0.06, "attachment": 0.07, "drive.proximity": 0.10, "drive.expression": 0.08},
    "陪聊": {"valence": 0.05, "attachment": 0.06, "drive.proximity": 0.08},
    # 冲突/受伤
    "被凶": {"valence": -0.16, "stress": 0.18, "tension": 0.15, "drive.avoidance": 0.12},
    "被忽视": {"valence": -0.10, "stress": 0.10, "tension": 0.12, "attachment": -0.05},
    "被冷落": {"valence": -0.13, "stress": 0.12, "tension": 0.16, "attachment": -0.08},
    "争执": {"valence": -0.15, "stress": 0.20, "arousal": 0.12, "tension": 0.18},
    "道歉": {"valence": 0.08, "stress": -0.12, "tension": -0.15},
    # 生理/日常
    "吃到好吃的": {"valence": 0.10, "hunger": -0.30, "drive.acquisition": 0.05},
    "饿了": {"hunger": 0.18, "stress": 0.06, "valence": -0.04},
    "累了": {"fatigue": 0.20, "energy": -0.18, "stress": 0.08},
    "休息好": {"fatigue": -0.22, "energy": 0.20, "stress": -0.10},
    # 认知
    "新鲜事": {"valence": 0.05, "arousal": 0.10, "drive.curiosity": 0.15},
    "被理解": {"valence": 0.11, "stress": -0.10, "attachment": 0.10, "drive.expression": 0.12},
    "被误会": {"valence": -0.09, "stress": 0.12, "drive.expression": 0.10},
}

#: 连续量的初始值
_AXES_INIT = {
    "valence": 0.58,      # 愉悦（0=很糟，1=很好）
    "arousal": 0.35,      # 激活（0=懒散，1=亢奋）
    "attachment": 0.55,   # 依恋
    "stress": 0.25,       # 压力
    "energy": 0.60,       # 精力
    "tension": 0.20,      # 关系张力
    "trust": 0.55,        # 信任
    "security": 0.60,     # 安全感
    "hunger": 0.35,       # 饥饿
    "fatigue": 0.30,      # 疲劳
    "sleepiness": 0.25,   # 睡意
}

DRIVES = ("curiosity", "proximity", "security", "acquisition", "avoidance", "expression")

#: 驱动力中文（摘要用；只取最强的那一个说，不然提示词又变长）
DRIVE_WORDS = {
    "curiosity": "想找点新鲜事",
    "proximity": "想离你近一点",
    "security": "想确认你还在",
    "acquisition": "想买点什么",
    "avoidance": "想躲一会儿",
    "expression": "想被听进去",
}


def _clamp(value, low=0.0, high=1.0):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return low
    if math.isnan(value) or math.isinf(value):
        return low
    return max(low, min(high, value))


def _half_life_toward(current, target, elapsed, half_life):
    """按半衰期把 current 拉向 target。"""
    if elapsed <= 0 or half_life <= 0:
        return current
    factor = 0.5 ** (elapsed / float(half_life))
    return target + (current - target) * factor


def _arrow(trend):
    return {1: "↑", -1: "↓"}.get(int(trend), "→")


def _intensity_word(value):
    for threshold, word in INTENSITY_WORDS:
        if value >= threshold:
            return word
    return ""


class MentalState:
    """她此刻的心相：离散情绪 + 连续量 + 趋势，全部自己维护。"""

    def __init__(self, store=None, now=None):
        self.store = store
        self._now = now or time.time
        self.data = self._blank(self._now())
        self._loaded = False

    # ------------------------------------------------------------------
    # 基础结构
    # ------------------------------------------------------------------
    @staticmethod
    def _blank(now=None):
        # 时间必须走注入的时钟：否则「最小停留时间」会用系统时间减注入时间，
        # 算成负数，情绪永远切不出去（自测踩过）。
        now = int(now if now is not None else time.time())
        return {
            "version": VERSION,
            "emotion": {"state": CALM, "intensity": 0.32, "since": now, "trend": 0},
            "axes": dict(_AXES_INIT),
            "ewma": dict(_AXES_INIT),
            "drives": {name: DRIVE_BASE for name in DRIVES},
            "relation": {
                "stage": "亲近",
                "trust": _AXES_INIT["trust"],
                "attachment": _AXES_INIT["attachment"],
                "security": _AXES_INIT["security"],
                "tension": _AXES_INIT["tension"],
                "trend": 0,
            },
            "physiology": {
                "energy": _AXES_INIT["energy"],
                "fatigue": _AXES_INIT["fatigue"],
                "hunger": _AXES_INIT["hunger"],
                "sleepiness": _AXES_INIT["sleepiness"],
                "pain": 0.0,
            },
            "focus": {"text": "", "until": 0},
            "meta": {"updated_at": now, "updated_by": "init"},
        }

    # ------------------------------------------------------------------
    # 存取
    # ------------------------------------------------------------------
    def load(self):
        if self._loaded:
            return self
        raw = None
        if self.store is not None:
            try:
                raw = self.store.kv_get(KV_KEY, None)
            except Exception as exc:  # pragma: no cover
                logger.debug("[amo_ms] 读取心相失败: %s" % exc)
        if isinstance(raw, dict) and raw.get("emotion"):
            self.data = self._merge(self._blank(self._now()), raw)
        self._loaded = True
        return self

    def save(self):
        self.data.setdefault("meta", {})["updated_at"] = int(self._now())
        if self.store is None:
            return self
        try:
            self.store.kv_set(KV_KEY, self.data)
        except Exception as exc:  # pragma: no cover
            logger.debug("[amo_ms] 保存心相失败: %s" % exc)
        return self

    @staticmethod
    def _merge(base, patch):
        """浅合并：缺字段补默认值，多字段保留（前向兼容）。"""
        if not isinstance(patch, dict):
            return base
        for key, value in patch.items():
            if isinstance(value, dict) and isinstance(base.get(key), dict):
                base[key] = MentalState._merge(base[key], value)
            else:
                base[key] = value
        return base

    # ------------------------------------------------------------------
    # 读数
    # ------------------------------------------------------------------
    @property
    def axes(self):
        return self.data["axes"]

    def get(self, path, default=None):
        """``get("drives.proximity")`` 这种点路径读取。"""
        node = self.data
        for part in str(path).split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    def _set_axis(self, name, value):
        self.data["axes"][name] = _clamp(value)
        if name in self.data["physiology"]:
            self.data["physiology"][name] = _clamp(value)
        if name in ("trust", "attachment", "security", "tension"):
            self.data["relation"][name] = _clamp(value)

    # ------------------------------------------------------------------
    # 时间推进：衰减 + 趋势
    # ------------------------------------------------------------------
    def tick(self, now=None):
        now = float(now if now is not None else self._now())
        meta = self.data.setdefault("meta", {})
        last = float(meta.get("ticked_at") or meta.get("updated_at") or now)
        elapsed = max(0.0, now - last)
        if elapsed > 0:
            axes = self.data["axes"]
            # 连续量回落到各自的「安静值」
            rest = {
                "stress": 0.22, "tension": 0.20, "hunger": 0.38,
                "fatigue": 0.30, "sleepiness": 0.25, "arousal": 0.32,
            }
            for name, target in rest.items():
                if name in axes:
                    axes[name] = _clamp(_half_life_toward(axes[name], target, elapsed, 1800.0))
            # 愉悦慢慢回中位（好心情不会一直持续，坏心情也会过去）
            axes["valence"] = _clamp(_half_life_toward(axes["valence"], 0.55, elapsed, 3600.0))
            # 依恋也会淡（半衰期长得多）：不然两小时后她还挂在「依恋」上
            axes["attachment"] = _clamp(_half_life_toward(axes["attachment"], 0.55, elapsed, 7200.0))
            self.data["relation"]["attachment"] = axes["attachment"]

            # 驱动力回落
            for name in DRIVES:
                self.data["drives"][name] = _clamp(
                    _half_life_toward(self.data["drives"].get(name, DRIVE_BASE),
                                      DRIVE_BASE, elapsed, DRIVE_HALF_LIFE)
                )

            # 情绪强度回落
            emotion = self.data["emotion"]
            emotion["intensity"] = _clamp(
                _half_life_toward(emotion.get("intensity", 0.35),
                                  INTENSITY_FLOOR, elapsed, INTENSITY_HALF_LIFE)
            )

            # 生理同步到 axes（能量/饥饿等由适配器写 physiology）
            for name in ("energy", "fatigue", "hunger", "sleepiness"):
                if name in self.data["physiology"]:
                    axes[name] = _clamp(self.data["physiology"][name])

        # 关注点过期
        focus = self.data.get("focus") or {}
        if focus.get("until") and now >= float(focus["until"]):
            self.data["focus"] = {"text": "", "until": 0}

        self._update_trend()
        # 衰减完要重新判定：不然两小时后她还挂在「依恋」上，只是强度归零
        self.refresh(now=now, decayed=True)
        meta["ticked_at"] = now
        meta["updated_at"] = int(now)
        return self

    def _update_trend(self):
        axes = self.data["axes"]
        ewma = self.data.setdefault("ewma", dict(axes))
        for name, value in axes.items():
            fast = ewma.get(name, value)
            fast = fast + (value - fast) * EWMA_FAST
            ewma[name] = fast
        # 情绪趋势：用愉悦 + 激活的合成比较
        emotion = self.data["emotion"]
        composite = axes["valence"] * 0.7 + axes["arousal"] * 0.3
        slow = ewma.get("valence", axis_default(axes, "valence")) * 0.7 + ewma.get("arousal", axis_default(axes, "arousal")) * 0.3
        delta = composite - slow
        emotion["trend"] = 1 if delta > TREND_DEADBAND else (-1 if delta < -TREND_DEADBAND else 0)
        rel = self.data["relation"]
        rel_delta = axes["attachment"] - ewma.get("attachment", axes["attachment"])
        rel["trend"] = 1 if rel_delta > TREND_DEADBAND else (-1 if rel_delta < -TREND_DEADBAND else 0)
        self._update_relation_stage()

    def _update_relation_stage(self):
        rel = self.data["relation"]
        score = rel["attachment"] * 0.5 + rel["trust"] * 0.3 + rel["security"] * 0.2 - rel["tension"] * 0.3
        current = rel.get("stage") or "亲近"
        try:
            index = RELATION_STAGES.index(current)
        except ValueError:
            index = 1
        if score >= 0.72 and index < 3:
            index += 1
        elif score <= 0.40 and index > 0 and current != RELATION_STAGES[index]:
            index -= 1
        rel["stage"] = RELATION_STAGES[max(0, min(len(RELATION_STAGES) - 1, index))]

    # ------------------------------------------------------------------
    # 事件冲击
    # ------------------------------------------------------------------
    def apply(self, event, weight=1.0, now=None):
        """把一件事写进心相。``weight`` 是关系权重（越亲近/越对立越大）。"""
        table = IMPACTS.get(str(event))
        if not table:
            return self
        factor = _clamp(weight, 0.0, 2.5) if weight else 1.0
        now = float(now if now is not None else self._now())
        for path, delta in table.items():
            change = delta * factor
            if path.startswith("drive."):
                name = path.split(".", 1)[1]
                if name in self.data["drives"]:
                    self.data["drives"][name] = _clamp(self.data["drives"][name] + change)
                continue
            if path == "joy":
                self._set_axis("valence", self.data["axes"]["valence"] + change)
                continue
            if path in self.data["axes"]:
                self._set_axis(path, self.data["axes"][path] + change)
        self.data["meta"]["updated_at"] = int(now)
        self.data["meta"]["last_event"] = str(event)
        self.refresh(now=now)
        return self

    def observe_legacy(self, feel):
        """用现有七情六欲读数校准连续量（兼容层：只读旧数据，不改旧数据）。"""
        if not isinstance(feel, dict) or not feel:
            return self

        def num(key, default=50.0):
            try:
                return float(feel.get(key, default))
            except (TypeError, ValueError):
                return default

        base = num("base", 34.0)

        def rel(key, default=0.0):
            # 旧刻度：base=常态；离常态越远情绪越强
            return _clamp(0.5 + (num(key, base) - base) / 120.0 + default)

        joy = rel("joy")
        sadness = rel("sadness")
        anger = rel("anger")
        fear = rel("fear")
        love = rel("love", 0.1)
        surprise = rel("surprise")
        valence = _clamp(0.5 + (joy * 0.8 + love * 0.3 + surprise * 0.1)
                         - (sadness * 0.7 + anger * 0.6 + fear * 0.5))
        arousal = _clamp(0.30 + anger * 0.30 + fear * 0.25 + surprise * 0.30 + joy * 0.15)
        stress = _clamp(0.18 + anger * 0.45 + fear * 0.40 + sadness * 0.30)
        attachment = _clamp(0.40 + love * 0.55)
        axes = self.data["axes"]
        # 观测融合：不直接覆盖，避免旧系统的噪声把她一把拽走
        axes["valence"] = _clamp(axes["valence"] * 0.6 + valence * 0.4)
        axes["arousal"] = _clamp(axes["arousal"] * 0.6 + arousal * 0.4)
        axes["stress"] = _clamp(axes["stress"] * 0.6 + stress * 0.4)
        axes["attachment"] = _clamp(axes["attachment"] * 0.7 + attachment * 0.3)
        axes["energy"] = _clamp(num("energy", 60.0) / 100.0)
        axes["hunger"] = _clamp(num("hunger", 50.0) / 100.0)
        self.data["physiology"]["energy"] = axes["energy"]
        self.data["physiology"]["hunger"] = axes["hunger"]
        self.refresh()
        return self

    def set_physiology(self, **values):
        """生理适配器写入（能量/疲劳/饥饿/睡意/疼痛，0~1 或 0~100）。"""
        for name, value in values.items():
            if name not in self.data["physiology"]:
                continue
            try:
                number = float(value)
            except (TypeError, ValueError):
                continue
            if number > 1.0:
                number /= 100.0
            self.data["physiology"][name] = _clamp(number)
            if name in self.data["axes"]:
                self.data["axes"][name] = _clamp(number)
        return self

    def set_focus(self, text, ttl=3600, now=None):
        """她现在在意什么（等他下班/在改代码/刚吵完架）。ttl 秒后自动过期。"""
        text = str(text or "").strip()
        if not text:
            self.data["focus"] = {"text": "", "until": 0}
            return self
        now = float(now if now is not None else self._now())
        self.data["focus"] = {"text": text[:24], "until": int(now + max(60, int(ttl)))}
        return self

    # ------------------------------------------------------------------
    # 状态判定（迟滞）
    # ------------------------------------------------------------------
    def _scores(self):
        a = self.data["axes"]
        valence, arousal, stress = a["valence"], a["arousal"], a["stress"]
        attachment, energy = a["attachment"], a["energy"]
        tension, security = a["tension"], a["security"]
        positive = max(0.0, valence - 0.5) * 2.0
        negative = max(0.0, 0.5 - valence) * 2.0
        return {
            CALM: 0.55 * (1.0 - abs(valence - 0.5) * 2.0) + 0.45 * (1.0 - stress),
            CHEERFUL: 0.70 * positive + 0.30 * energy,
            EXCITED: 0.55 * arousal + 0.45 * positive,
            DOWN: 0.65 * negative + 0.35 * (1.0 - energy),
            IRRITATED: 0.55 * stress + 0.25 * arousal + 0.20 * tension,
            TENSE: 0.60 * stress + 0.20 * (1.0 - energy) + 0.20 * arousal,
            CLINGY: 0.65 * attachment + 0.20 * (1.0 - security) + 0.15 * (1.0 - energy),
            DISTANT: 0.55 * (1.0 - attachment) + 0.25 * tension + 0.20 * (1.0 - arousal),
        }

    def _intensity(self):
        """强度 = 连续量整体偏离「安静态」的幅度（不是状态分数）。

        这样「平静」天然是低强度（不会出现「很平静」），而「烦躁/依恋」被推起来
        时强度自然变大；也就不用为每个状态单独标定强度。
        """
        a = self.data["axes"]
        rest = {"valence": 0.55, "arousal": 0.32, "stress": 0.22, "tension": 0.20, "attachment": 0.55}
        devs = [abs(a.get(name, 0.5) - base) for name, base in rest.items()]
        dev = sum(devs) / max(1, len(devs))
        return _clamp(0.16 + dev * 2.4)

    def refresh(self, now=None, decayed=False):
        """根据连续量决定「还是不是这个情绪」——带门槛和最小停留时间。

        ``decayed=True`` 表示这次是时间推进触发的重判（不是新事件），
        只有「明显该换了」才动，避免光靠衰减把状态甩来甩去。
        """
        now = float(now if now is not None else self._now())
        scores = self._scores()
        emotion = self.data["emotion"]
        current = emotion.get("state") or CALM
        current_score = scores.get(current, 0.0)
        ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
        best_state, best_score = ranked[0]
        second_score = ranked[1][1] if len(ranked) > 1 else 0.0
        since = float(emotion.get("since") or 0)
        dwell = now - since if since else 1e9
        margin = SWITCH_MARGIN if not decayed else SWITCH_MARGIN * 1.6
        # 强刺激可以穿透最小停留时间（一句狠话确实能当场翻脸）；
        # 反过来，强度已经落到底、又该回平静时，也允许立刻退场。
        strong = (best_score - current_score) >= STRONG_BREAK
        release = (current != CALM and best_state == CALM and self._intensity() <= RELEASE_INTENSITY)
        can_switch = best_state != current and (
            (best_score >= current_score + margin and dwell >= MIN_DWELL) or strong or release
        )
        if can_switch:
            emotion["state"] = best_state
            emotion["since"] = int(now)
            emotion["switch_reason"] = "decay" if decayed else "event"
        target_intensity = self._intensity()
        # 平滑一下，别让强度跟着单次事件跳
        blend = 0.55 if decayed else 0.45
        emotion["intensity"] = _clamp(
            emotion.get("intensity", 0.3) * blend + target_intensity * (1.0 - blend)
        )
        emotion["score"] = round(scores.get(emotion["state"], best_score), 3)
        emotion["margin"] = round(best_score - second_score, 3)
        self._update_trend()
        return self

    # ------------------------------------------------------------------
    # 对外结论
    # ------------------------------------------------------------------
    def summary(self, with_focus=True, max_chars=110):
        """给模型的一两行结论。**只有结论，没有内部数值**。"""
        emotion = self.data["emotion"]
        state = emotion.get("state") or CALM
        # 平静不加程度副词：「有点平静」「很平静」都不像人说出来的话
        word = "" if state == CALM else _intensity_word(emotion.get("intensity", 0.35))
        head = "心情：%s%s%s" % (word, state, _arrow(emotion.get("trend", 0)))
        parts = [head]

        energy = self.data["axes"]["energy"]
        if energy >= 0.70:
            parts.append("精力足")
        elif energy <= 0.32:
            parts.append("有点撑不住")
        elif energy <= 0.45:
            parts.append("有点累")

        hunger = self.data["axes"]["hunger"]
        if hunger >= 0.75:
            parts.append("很饿")
        elif hunger >= 0.62:
            parts.append("想吃东西")

        stress = self.data["axes"]["stress"]
        if stress >= 0.72:
            parts.append("心里堵")

        drives = self.data.get("drives") or {}
        top = max(drives.items(), key=lambda kv: kv[1]) if drives else None
        if top and top[1] >= 0.55:
            words = DRIVE_WORDS.get(top[0])
            if words:
                parts.append(words)

        if with_focus:
            focus = (self.data.get("focus") or {}).get("text")
            if focus:
                parts.append("在意：%s" % focus)

        text = "；".join(parts) + "。"
        if len(text) > max_chars:
            text = text[: max_chars - 1] + "。"
        return text

    def one_liner(self):
        """日志/面板一行。"""
        emotion = self.data["emotion"]
        return "%s%.2f%s / 精力%.2f 饿%.2f 压%.2f" % (
            emotion.get("state"), emotion.get("intensity", 0.0),
            _arrow(emotion.get("trend", 0)),
            self.data["axes"]["energy"], self.data["axes"]["hunger"],
            self.data["axes"]["stress"],
        )

    def snapshot(self):
        """给面板的完整状态（不影响提示词）。"""
        data = json.loads(json.dumps(self.data, ensure_ascii=False))
        data["summary"] = self.summary()
        data["scores"] = {name: round(score, 3) for name, score in self._scores().items()}
        return data

    def signature(self):
        """状态指纹：面板/增量注入用来判断「有没有变」。"""
        emotion = self.data["emotion"]
        raw = "%s|%.2f|%d|%s" % (
            emotion.get("state"), emotion.get("intensity", 0.0),
            emotion.get("trend", 0), self.summary(with_focus=False),
        )
        return hashlib.md5(raw.encode("utf-8")).hexdigest()[:12]

    # ------------------------------------------------------------------
    # 与旧系统对齐（只读旧值，写完立刻回写新值）
    # ------------------------------------------------------------------
    def legacy_values(self):
        """按七情六欲的形状给一份读数，供还没迁移的旧代码/老面板读取。"""
        a = self.data["axes"]
        base = 34.0
        scale = 90.0

        def out(value, offset=0.0):
            return round(base + (value - 0.5) * scale + offset, 1)

        return {
            "joy": out(a["valence"], 6),
            "anger": out(a["stress"], 6),
            "sadness": out(1.0 - a["valence"], -4),
            "fear": out(a["stress"], -6),
            "love": out(a["attachment"], 8),
            "disgust": out(a["tension"], -10),
            "surprise": out(a["arousal"], 0),
            "desire_eye": out(a["arousal"], 2),
            "desire_ear": out(a["attachment"], -2),
            "desire_nose": out(a["hunger"], -4),
            "desire_tongue": out(a["hunger"], 4),
            "desire_body": out(a["attachment"], 4),
            "desire_mind": out(a["attachment"], 0),
            "hunger": round(a["hunger"] * 100.0, 1),
            "energy": round(a["energy"] * 100.0, 1),
            "base": base,
        }


def axis_default(axes, name, fallback=0.5):
    try:
        return float(axes.get(name, fallback))
    except (TypeError, ValueError):
        return fallback
