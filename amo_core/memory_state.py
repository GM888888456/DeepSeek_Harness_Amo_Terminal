# -*- coding: utf-8 -*-
"""Memory State Updater：把「事实」从只能追加的记忆，升级成会更新当前状态的记忆。

用户 2026-12-01 的原话：
「前几天我要去面试，后几天我已经进公司了、我在吃食堂，Amo 还问面试有消息了吗？」
根因不是记忆太少，而是旧事实和新事实同时存在，模型自己挑一个相信。

这一层只做四件事：

1. ``memory_state``：每个 uid 每个 topic/slot 只保留**一个当前值**；
2. ``memory_state_history``：旧值不删除，进历史，知道「面试 → 已入职」；
3. 新事实覆盖旧事实时，把旧状态相关的旧记忆标 superseded（不再召回）；
4. 回复前只注入当前状态，并过滤掉与当前状态冲突的旧记忆。

不在这层做回复决策，也不把全部历史记忆塞给模型。
"""
from __future__ import annotations

import json
import logging
import re
import time
from datetime import datetime, timedelta, timezone

try:
    from astrbot.api import logger
except Exception:  # pragma: no cover - 单元测试/脱框架运行
    logger = logging.getLogger("amo_terminal")

_TZ = timezone(timedelta(hours=8))

#: 低于这个置信度不覆盖旧状态（模型拿不准就保留旧的）
MIN_CONFIDENCE = 0.60

#: 状态抽取器系统提示词（独立任务，不加载人格/世界/聊天历史）
STATE_EXTRACT_SYSTEM = """你是“事实状态更新器”。只输出 JSON，不要解释。
输入：现有状态（JSON 数组）和最近聊天（[他] 是用户说的，[我] 是角色说的）。
只处理 [他] 的行，只记录用户明确说出的、关于他自己的事实。
不要记录：疑问、猜测、玩笑、别人的事、角色的话、重复的旧事。
同一主题只能有一个当前值；新事实覆盖旧事实。
“明天/后天/下周要去面试”是计划，不是当前状态：放 schedule，不要写 employment.status；
只有“正在找工作/在面试/面试完了/已入职/离职了”才写 employment.status。
现有状态里已经是同样的值，不要重复输出（no_change=true）。
无法确定时不要更新。
topic 用：employment, location, schedule, project, health, relationship,
device, goal, recent_event。
slot 用：status, current, today, company, last。
employment.status 只取 seeking/interviewing/interviewed/employed/unemployed/student；
health 只记生病/受伤/不舒服，作息习惯不要写 health；
recent_event 的 slot 用 last；schedule 的 slot 用 today；
validity 只取 temporary/current/stable；temporary 必须给 expires_in_hours。
输出：
{"updates":[{"topic":"employment","slot":"status","value":"employed","label":"已入职","confidence":0.95,"validity":"current","expires_in_hours":0,"evidence":"我今天第一天正式上班"}],"no_change":false}"""

#: 当前状态注入的字数上限
STATE_RENDER_BUDGET = 320

#: 状态值最长字符
MAX_VALUE_CHARS = 80

#: 状态表：一个 uid 的同一个 topic/slot 只有一行
STATE_SCHEMA = """
CREATE TABLE IF NOT EXISTS memory_state (
    uid TEXT NOT NULL,
    topic TEXT NOT NULL,
    slot TEXT NOT NULL,
    value TEXT DEFAULT '',
    label TEXT DEFAULT '',
    status TEXT DEFAULT '',
    confidence REAL DEFAULT 0,
    validity TEXT DEFAULT 'current',
    source TEXT DEFAULT '',
    evidence TEXT DEFAULT '',
    updated_at REAL DEFAULT 0,
    last_seen_at REAL DEFAULT 0,
    expires_at REAL DEFAULT 0,
    previous_value TEXT DEFAULT '',
    memory_ids TEXT DEFAULT '[]',
    PRIMARY KEY(uid, topic, slot)
);
CREATE TABLE IF NOT EXISTS memory_state_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uid TEXT NOT NULL,
    topic TEXT NOT NULL,
    slot TEXT NOT NULL,
    old_value TEXT DEFAULT '',
    new_value TEXT DEFAULT '',
    old_status TEXT DEFAULT '',
    new_status TEXT DEFAULT '',
    reason TEXT DEFAULT '',
    evidence TEXT DEFAULT '',
    at REAL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_state_history ON memory_state_history(uid, at DESC);
"""


def build_state_prompt(current_state, lines):
    """状态抽取器的 user prompt：现有状态 + 最近 [他] 的话。"""
    brief = []
    for row in current_state or []:
        if not isinstance(row, dict):
            continue
        brief.append({
            "topic": str(row.get("topic") or ""),
            "slot": str(row.get("slot") or ""),
            "value": str(row.get("value") or ""),
            "label": str(row.get("label") or ""),
        })
    return (
        "现有状态：\n" + json.dumps(brief, ensure_ascii=False)
        + "\n\n最近聊天：\n" + "\n".join(str(line) for line in (lines or [])[-16:])
    )


def ensure_state_schema(conn):
    """建表；AmoDB.init() 和单测都调这里，SQL 只有一份。"""
    conn.executescript(STATE_SCHEMA)
    conn.commit()


# ---------------------------------------------------------------- 规范化

_TOPIC_ALIASES = {
    "工作": "employment", "职业": "employment", "就业": "employment",
    "工作状态": "employment", "employment": "employment",
    "地点": "location", "位置": "location", "所在地": "location",
    "城市": "location", "location": "location",
    "项目": "project", "project": "project",
    "日程": "schedule", "计划": "schedule", "schedule": "schedule",
    "身体": "health", "健康": "health", "health": "health",
    "关系": "relationship", "relationship": "relationship",
    "活动": "activity", "正在做": "activity", "activity": "activity",
    "最近": "recent_event", "事件": "recent_event", "recent_event": "recent_event",
    "设备": "device", "device": "device",
    "目标": "goal", "近期目标": "goal", "goal": "goal",
}

_SLOT_ALIASES = {
    "状态": "status", "status": "status",
    "当前": "current", "现在": "current", "current": "current",
    "今天": "today", "today": "today",
    "公司": "company", "company": "company",
    "城市": "current", "地点": "current",
    "最近": "last", "last": "last",
}

_EMPLOYMENT_ALIASES = {
    "seeking": "seeking", "interviewing": "interviewing",
    "interviewed": "interviewed", "employed": "employed",
    "unemployed": "unemployed", "student": "student",
    "求职": "seeking", "找工作": "seeking", "找工作中": "seeking", "待业": "seeking",
    "面试中": "interviewing", "准备面试": "interviewing", "要去面试": "interviewing",
    "面试": "interviewing",
    "面试完": "interviewed", "面试过了": "interviewed", "等通知": "interviewed",
    "等消息": "interviewed",
    "入职": "employed", "已入职": "employed", "在职": "employed",
    "上班": "employed", "工作": "employed", "转正": "employed", "试用期": "employed",
    "职员": "employed", "员工": "employed",
    "辞职": "unemployed", "离职": "unemployed", "失业": "unemployed",
    "被裁": "unemployed", "没工作": "unemployed",
    "不干了": "unemployed", "被开": "unemployed", "被炒": "unemployed",
    "下岗": "unemployed", "待业": "unemployed",
    "找到工作": "employed", "跳槽": "employed", "转行": "employed",
    "换工作": "employed",
    "学生": "student", "上学": "student", "在读": "student",
}

_EMPLOYMENT_LABELS = {
    "seeking": "找工作",
    "interviewing": "面试中",
    "interviewed": "面试完等通知",
    "employed": "已入职",
    "unemployed": "待业",
    "student": "在读",
}


def _norm_key(value, aliases, limit=24):
    text = str(value or "").strip().lower()
    text = text.replace("-", "_").replace(" ", "_")
    text = re.sub(r"[^a-z0-9_\u4e00-\u9fff]+", "_", text).strip("_")
    text = aliases.get(text, text)
    return text[:limit]


def _norm_confidence(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if number > 1.0 and number <= 100.0:
        number /= 100.0
    return round(max(0.0, min(1.0, number)), 2)


def _norm_employment(value):
    text = str(value or "").strip().lower()
    if text in _EMPLOYMENT_ALIASES:
        return _EMPLOYMENT_ALIASES[text]
    for key, canon in _EMPLOYMENT_ALIASES.items():
        if key and key in text:
            return canon
    return ""


def normalize_update(raw, now=None):
    """把模型给的一条 update 规范化；不合格返回 None（不覆盖旧状态）。"""
    if not isinstance(raw, dict):
        return None
    now = float(now or time.time())
    topic = _norm_key(raw.get("topic"), _TOPIC_ALIASES)
    slot = _norm_key(raw.get("slot"), _SLOT_ALIASES)
    if not topic or not slot:
        return None
    value = str(raw.get("value") or raw.get("status") or raw.get("state") or "").strip()
    label = str(raw.get("label") or "").strip()
    confidence = _norm_confidence(raw.get("confidence"))
    if not value or confidence < MIN_CONFIDENCE:
        return None
    validity = str(raw.get("validity") or "current").strip().lower()
    if validity not in ("temporary", "current", "stable"):
        validity = "current"
    try:
        hours = float(raw.get("expires_in_hours") or 0)
    except (TypeError, ValueError):
        hours = 0.0
    if validity == "temporary" and hours <= 0:
        hours = 8.0
    if hours > 24 * 30:
        hours = 24 * 30
    status = str(raw.get("status") or "").strip()
    # 槽位归一到渲染认识的 key
    if topic == "recent_event":
        slot = "last"
    if topic == "schedule" and slot == "current":
        slot = "today"
    # health 只收「真的不舒服」；作息习惯不要伪装成身体状态
    if topic == "health" and not re.search(
            r"(病|疼|痛|感冒|发烧|咳嗽|不舒服|难受|住院|手术|吃药|受伤|过敏|失眠)", value + label):
        return None
    if topic == "employment" and slot == "status":
        canonical = _norm_employment(value) or _norm_employment(status)
        if not canonical:
            return None
        value, status = canonical, canonical
        label = label or _EMPLOYMENT_LABELS.get(canonical, canonical)
    if not label:
        label = value[:40]
    return {
        "topic": topic,
        "slot": slot,
        "value": value[:MAX_VALUE_CHARS],
        "label": label[:60],
        "status": status[:MAX_VALUE_CHARS],
        "confidence": confidence,
        "validity": validity,
        "expires_at": now + hours * 3600 if validity == "temporary" else 0.0,
        "evidence": str(raw.get("evidence") or "").strip()[:120],
        "source": str(raw.get("source") or "user_explicit").strip()[:24],
    }


# ---------------------------------------------------------------- 状态存储

class StateStore:
    """memory_state / memory_state_history 的读写。

    只依赖一个带 ``conn`` 和 ``lock`` 的对象（生产是 AmoDB，单测是内存 SQLite）。
    """

    def __init__(self, db):
        self.db = db

    @property
    def conn(self):
        return self.db.conn

    @property
    def lock(self):
        return self.db.lock

    def all(self, uid, now=None):
        uid = str(uid or "").strip()
        if not uid:
            return []
        current = float(now or time.time())
        self.expire(uid, current)
        with self.lock:
            rows = self.conn.execute(
                "SELECT * FROM memory_state WHERE uid=? ORDER BY topic, slot",
                (uid,),
            ).fetchall()
        return [dict(row) for row in rows]

    def get(self, uid, topic, slot):
        with self.lock:
            row = self.conn.execute(
                "SELECT * FROM memory_state WHERE uid=? AND topic=? AND slot=?",
                (str(uid), str(topic), str(slot)),
            ).fetchone()
        return dict(row) if row else None

    def expire(self, uid, now=None):
        """临时状态到期：进历史，从当前状态删除。"""
        uid = str(uid or "").strip()
        current = float(now or time.time())
        with self.lock:
            rows = self.conn.execute(
                "SELECT * FROM memory_state WHERE uid=? AND expires_at>0 AND expires_at<=?",
                (uid, current),
            ).fetchall()
            for row in rows:
                self.conn.execute(
                    "INSERT INTO memory_state_history(uid, topic, slot, old_value, new_value, "
                    "old_status, new_status, reason, evidence, at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (uid, row["topic"], row["slot"], row["value"], "", row["status"], "",
                     "expired", row["evidence"] or "", current),
                )
            if rows:
                self.conn.execute(
                    "DELETE FROM memory_state WHERE uid=? AND expires_at>0 AND expires_at<=?",
                    (uid, current),
                )
                self.conn.commit()
        return [dict(row) for row in rows]

    def apply(self, uid, update, now=None):
        """写入一条规范化后的更新。同值只续期，不同值进历史再覆盖。"""
        uid = str(uid or "").strip()
        current = float(now or time.time())
        topic, slot = update["topic"], update["slot"]
        with self.lock:
            row = self.conn.execute(
                "SELECT * FROM memory_state WHERE uid=? AND topic=? AND slot=?",
                (uid, topic, slot),
            ).fetchone()
            old = dict(row) if row else None
            if old and str(old.get("value") or "") == update["value"] \
                    and str(old.get("status") or "") == update["status"]:
                expires = update["expires_at"] or float(old.get("expires_at") or 0)
                self.conn.execute(
                    "UPDATE memory_state SET last_seen_at=?, confidence=MAX(confidence, ?), "
                    "label=CASE WHEN ?<>'' THEN ? ELSE label END, "
                    "evidence=CASE WHEN ?<>'' THEN ? ELSE evidence END, expires_at=? "
                    "WHERE uid=? AND topic=? AND slot=?",
                    (current, update["confidence"], update["label"], update["label"],
                     update["evidence"], update["evidence"], expires, uid, topic, slot),
                )
                self.conn.commit()
                return {"result": "same", "old": old, "new": update}

            previous = str(old.get("value") or "") if old else ""
            if old:
                self.conn.execute(
                    "INSERT INTO memory_state_history(uid, topic, slot, old_value, new_value, "
                    "old_status, new_status, reason, evidence, at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (uid, topic, slot, old.get("value") or "", update["value"],
                     old.get("status") or "", update["status"], "updated",
                     update["evidence"], current),
                )
            self.conn.execute(
                "INSERT INTO memory_state(uid, topic, slot, value, label, status, confidence, "
                "validity, source, evidence, updated_at, last_seen_at, expires_at, "
                "previous_value, memory_ids) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(uid, topic, slot) DO UPDATE SET "
                "value=excluded.value, label=excluded.label, status=excluded.status, "
                "confidence=excluded.confidence, validity=excluded.validity, "
                "source=excluded.source, evidence=excluded.evidence, "
                "updated_at=excluded.updated_at, last_seen_at=excluded.last_seen_at, "
                "expires_at=excluded.expires_at, previous_value=excluded.previous_value",
                (uid, topic, slot, update["value"], update["label"], update["status"],
                 update["confidence"], update["validity"], update["source"],
                 update["evidence"], current, current, update["expires_at"],
                 previous, "[]"),
            )
            self.conn.commit()
        return {"result": "changed" if old else "created", "old": old, "new": update,
                "previous_value": previous}

    def history(self, uid, limit=20):
        with self.lock:
            rows = self.conn.execute(
                "SELECT * FROM memory_state_history WHERE uid=? ORDER BY id DESC LIMIT ?",
                (str(uid), max(1, int(limit or 20))),
            ).fetchall()
        return [dict(row) for row in rows]

    def set_previous(self, uid, topic, slot, value):
        """补写 previous_value（首次状态是从旧记忆推断出来的时候用）。"""
        with self.lock:
            self.conn.execute(
                "UPDATE memory_state SET previous_value=? WHERE uid=? AND topic=? AND slot=?",
                (str(value or ""), str(uid), str(topic), str(slot)),
            )
            self.conn.commit()
        return True

    def record_history(self, uid, topic, slot, old_value, new_value, reason="",
                       evidence="", now=None):
        """补一条推断出来的迁移（例如旧记忆是面试、当前状态直接是已入职）。"""
        with self.lock:
            self.conn.execute(
                "INSERT INTO memory_state_history(uid, topic, slot, old_value, new_value, "
                "old_status, new_status, reason, evidence, at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (str(uid), str(topic), str(slot), str(old_value or ""),
                 str(new_value or ""), str(old_value or ""), str(new_value or ""),
                 str(reason or ""), str(evidence or ""), float(now or time.time())),
            )
            self.conn.commit()
        return True


# ---------------------------------------------------------------- 渲染

def _stamp(ts):
    try:
        return datetime.fromtimestamp(float(ts), _TZ).strftime("%m-%d")
    except Exception:
        return ""


def _has(text, words):
    return any(word in text for word in words)


def _fresh(row, seconds, now):
    try:
        return now - float(row.get("last_seen_at") or row.get("updated_at") or 0) <= seconds
    except Exception:
        return False


def _employment_word(status):
    return _EMPLOYMENT_LABELS.get(status, status or "")


def render_state(store, uid, query="", now=None, budget=STATE_RENDER_BUDGET):
    """把当前状态渲染成一段很短的提示词块；没有状态返回空串。"""
    now = float(now or time.time())
    rows = store.all(uid, now=now)
    if not rows:
        return ""
    data = {(row.get("topic"), row.get("slot")): row for row in rows}
    text_query = str(query or "")

    core, optional = [], []

    employment = data.get(("employment", "status"))
    if employment:
        label = _employment_word(str(employment.get("status") or employment.get("value") or ""))
        line = "工作：" + (label or str(employment.get("label") or ""))
        company = data.get(("employment", "company"))
        if company and str(company.get("label") or company.get("value") or "").strip():
            line += "（%s）" % str(company.get("label") or company.get("value")).strip()
        stamp = _stamp(employment.get("updated_at"))
        if stamp:
            line += "（%s 更新）" % stamp
        core.append(line)

    location = data.get(("location", "current"))
    if location:
        label = str(location.get("label") or location.get("value") or "").strip()
        if label:
            line = "所在地：" + label
            stamp = _stamp(location.get("updated_at"))
            if stamp:
                line += "（%s 更新）" % stamp
            core.append(line)

    activity = data.get(("activity", "current"))
    if activity and _fresh(activity, 12 * 3600, now):
        optional.append("现在：" + str(activity.get("label") or activity.get("value") or ""))

    schedule = data.get(("schedule", "today")) or data.get(("schedule", "current"))
    if schedule and (_fresh(schedule, 30 * 3600, now)
                     or _has(text_query, ("今天", "明天", "安排", "日程", "上班", "下班"))):
        optional.append("今天：" + str(schedule.get("label") or schedule.get("value") or ""))

    health = data.get(("health", "current"))
    if health and (_fresh(health, 72 * 3600, now)
                   or _has(text_query, ("身体", "病", "感冒", "发烧", "医院", "疼", "难受"))):
        optional.append("身体：" + str(health.get("label") or health.get("value") or ""))

    project = data.get(("project", "current"))
    if project and _has(text_query, ("项目", "做", "开发", "上线", "工作", "代码")):
        optional.append("在做：" + str(project.get("label") or project.get("value") or ""))

    relationship = data.get(("relationship", "status"))
    if relationship and _has(text_query, ("关系", "对象", "恋", "朋友", "家人", "喜欢")):
        optional.append("关系：" + str(relationship.get("label") or relationship.get("value") or ""))

    recent = data.get(("recent_event", "last"))
    if recent and _has(text_query, ("最近", "昨天", "前天", "刚才", "发生", "怎么样")):
        optional.append("最近：" + str(recent.get("label") or recent.get("value") or ""))

    device = data.get(("device", "current"))
    if device and _has(text_query, ("手机", "电脑", "设备", "换", "买")):
        optional.append("设备：" + str(device.get("label") or device.get("value") or ""))

    goal = data.get(("goal", "current"))
    if goal and _has(text_query, ("目标", "打算", "计划", "想", "准备")):
        optional.append("目标：" + str(goal.get("label") or goal.get("value") or ""))

    lines = list(core)
    for line in optional:
        lines.append(line)

    status = str((employment or {}).get("status") or "")
    previous = str((employment or {}).get("previous_value") or "")
    if status in ("employed", "unemployed", "student") and previous in (
            "seeking", "interviewing", "interviewed"):
        footer = ("（他现在的状态以此为准。记忆里说他在面试、找工作的是过去，"
                  "不要问「面试有消息了吗」；除非他这轮自己又提到面试。）")
    elif status in ("interviewing", "seeking"):
        footer = "（他还在面试/找工作；可以问进展，但别把计划当成已经发生。）"
    elif status == "interviewed":
        footer = "（他面试完了、在等结果；别当成已经入职，也别再问「准备得怎么样」。）"
    elif status == "unemployed":
        footer = "（他现在待业/离职了；别把记忆里的上班当成现在，除非他这轮提到工作。）"
    else:
        footer = "（当前状态以此为准；记忆里与这里冲突的是过去，不要当现在。）"

    while optional and len("\n".join(lines + [footer])) > budget:
        optional.pop()
        lines = list(core) + optional
    text = "\n".join(lines + [footer])
    return "【当前状态】\n" + text if lines else ""


def filter_memories(store, uid, memories, query="", now=None):
    """丢掉与当前状态冲突的旧记忆（典型：已入职了还召回「在准备面试」）。

    用户这轮自己提到面试/工作话题时不过滤——让当前状态块去解释新旧。
    """
    items = list(memories or [])
    if not items:
        return items
    rows = store.all(uid, now=now)
    if not rows:
        return items
    data = {(row.get("topic"), row.get("slot")): row for row in rows}
    employment = data.get(("employment", "status"))
    if not employment:
        return items
    status = str(employment.get("status") or employment.get("value") or "")
    stale = {
        "employed": ("面试", "求职", "找工作", "投简历", "等通知", "笔试"),
        "unemployed": ("入职", "在职", "上班", "公司"),
        "student": ("入职", "在职", "上班", "公司"),
        "interviewing": ("已入职", "已经上班", "在职"),
        "seeking": ("已入职", "已经上班", "在职"),
    }.get(status)
    if not stale:
        return items
    text_query = str(query or "")
    # 只有他这轮真的又提到旧话题，才放旧记忆进来；
    # 说「今天在公司食堂吃饭」不算重提面试。
    bypass = {
        "employed": ("面试", "求职", "找工作", "投简历", "笔试"),
        "unemployed": ("工作", "上班", "公司", "入职", "辞职", "离职", "失业"),
        "student": ("上学", "学校", "学生", "工作"),
    }.get(status, ("面试", "求职", "找工作", "投简历", "笔试"))
    if _has(text_query, bypass):
        return items
    out = []
    for item in items:
        content = str(item.get("content") or "") if isinstance(item, dict) else str(item or "")
        if _has(content, stale):
            continue
        out.append(item)
    return out


# ---------------------------------------------------------------- 旧记忆退休

#: 状态变化时，旧状态对应的关键词；命中的旧记忆标 superseded
_RETIRE_WORDS = {
    "seeking": ("找工作", "求职", "投简历", "面试", "笔试"),
    "interviewing": ("面试", "笔试", "等通知", "等消息"),
    "interviewed": ("面试", "等通知", "等消息"),
    "employed": ("入职", "上班", "公司", "工作"),
    "unemployed": ("辞职", "离职", "失业", "没工作"),
    "student": ("上学", "在读", "学生"),
}



# ---------------------------------------------------------------- 插件方法

class MemoryStateMixin:
    """挂在 HumanCorePlugin 上；不直接决定回复。"""

    def _state_store(self):
        store = getattr(self, "_memory_state_store", None)
        if store is None:
            store = StateStore(self.db)
            self._memory_state_store = store
        return store

    def _state_snapshot(self, uid):
        try:
            return self._state_store().all(uid)
        except Exception as exc:
            logger.debug("[amo] 读当前状态失败: %s" % exc)
            return []

    def _state_render(self, uid, query=""):
        try:
            return render_state(self._state_store(), uid, query)
        except Exception as exc:
            logger.debug("[amo] 渲染当前状态失败: %s" % exc)
            return ""

    def _state_filter_memories(self, uid, memories, query=""):
        try:
            return filter_memories(self._state_store(), uid, memories, query)
        except Exception as exc:
            logger.debug("[amo] 过滤旧状态记忆失败: %s" % exc)
            return memories

    def _state_note(self, uid, text, event=None):
        """每轮用户消息后做一次便宜检测。

        返回 True 表示强状态信号（入职/面试/搬家…），调用方应在本轮回复前
        等状态更新完成；弱信号只记 dirty，后台慢慢抽。
        """
        if not self.cfg_bool("memory_state_enabled", True):
            return
        uid = str(uid or "").strip()
        text = str(text or "")
        if not uid or not text:
            return
        # 强信号必须是「他在说自己」的陈述；「面试有消息了吗」这种问句不算
        strong = bool(_STRONG_STATE_RE.search(text)) and bool(_STATE_STATEMENT_RE.search(text))
        weak = bool(_WEAK_STATE_RE.search(text))
        if not (strong or weak):
            return
        try:
            private = bool(event.is_private_chat()) if event is not None else True
        except Exception:
            private = True
        relation = ""
        try:
            relation = str((self.db.get_profile(uid) or {}).get("relation") or "")
        except Exception:
            pass
        # 群里别人的状态不追；只有他本人（私聊/恋人）才值得长期记
        if not private and relation not in ("相恋", "恋人", "主人"):
            return
        umo = ""
        try:
            umo = str(event.unified_msg_origin or "") if event is not None else ""
        except Exception:
            umo = ""
        if not private:
            try:
                home = str((self.db.get_profile(uid) or {}).get("private_umo") or "")
                if home:
                    umo = home
            except Exception:
                pass
        try:
            self.db.kv_set("state_dirty:" + uid,
                           {"text": text[:200], "ts": time.time(), "strong": strong})
        except Exception:
            pass
        now = time.time()
        try:
            last = float(self.db.kv_get("state_last_check_ts:" + uid, 0) or 0)
        except Exception:
            last = 0.0
        # 强信号：返回 True，让调用方在本轮回复前把状态更新完（最多等 10 秒）
        if strong:
            return True
        if last and now - last < 300:
            return False
        try:
            self._spawn(self._state_refresh(uid, umo, reason="message", extra_text=text))
        except Exception as exc:
            logger.debug("[amo] 状态抽取调度失败: %s" % exc)
        return False

    async def _state_refresh(self, uid, umo="", lines=None, reason="", force=False,
                             extra_text=""):
        """调一次状态抽取器，更新 current_state。失败绝不影响聊天。"""
        if not self.cfg_bool("memory_state_enabled", True):
            return {}
        uid = str(uid or "").strip()
        if not uid:
            return {}
        refreshing = getattr(self, "_state_refreshing", None)
        if refreshing is None:
            refreshing = set()
            self._state_refreshing = refreshing
        if uid in refreshing:
            return {}
        refreshing.add(uid)
        try:
            now = time.time()
            if not force:
                try:
                    last = float(self.db.kv_get("state_last_check_ts:" + uid, 0) or 0)
                except Exception:
                    last = 0.0
                if last and now - last < 300:
                    return {}
            if lines is None:
                # 取 60 行再筛 [他]：16 行里常常只剩几条他的话，
                # 会把「在上班啊」这种关键状态漏在窗口外。
                rows = await self._recent_by_uid(uid, 60, umo=umo)
                lines = []
                for row in rows or []:
                    if not isinstance(row, dict):
                        continue
                    content = str(row.get("content") or "").strip()
                    if not content:
                        continue
                    role = str(row.get("role") or "")
                    who = "[我]" if role in ("bot", "assistant") else "[他]"
                    lines.append(who + " " + content[:160])
            lines = [str(line) for line in (lines or []) if str(line).startswith("[他]")][-12:]
            # 群聊里说的话不一定会立刻出现在私聊窗口；把当前这句补进样本
            current_text = str(extra_text or "").strip()
            if current_text and not any(current_text[:60] in line for line in lines):
                lines.append("[他] " + current_text[:160])
            if not lines:
                return {}
            current = self._state_snapshot(uid)
            updates = await self.llm.extract_state_changes(umo, current, lines)
            changes = self._state_apply(uid, updates, source="user_explicit")
            for change in changes:
                try:
                    await self._state_retire_memories(uid, change)
                except Exception as exc:
                    logger.debug("[amo] 退休旧状态记忆失败: %s" % exc)
            try:
                self.db.kv_set("state_last_check_ts:" + uid, now)
                self.db.kv_set("state_dirty:" + uid, 0)
            except Exception:
                pass
            if changes:
                logger.info("[amo] 当前状态更新：%s（%s）%s"
                            % ((self.db.get_profile(uid) or {}).get("name") or uid, uid,
                               "; ".join("%s.%s=%s" % (c["new"]["topic"], c["new"]["slot"],
                                                       c["new"]["label"])
                                         for c in changes)))
            return {"updates": len(updates or []), "changes": len(changes)}
        except Exception as exc:
            logger.debug("[amo] 状态抽取失败（不影响聊天）: %s" % exc)
            return {}
        finally:
            refreshing.discard(uid)

    def _state_apply(self, uid, updates, source="user_explicit"):
        store = self._state_store()
        changes = []
        now = time.time()
        for raw in updates or []:
            update = normalize_update(raw, now)
            if not update:
                continue
            update["source"] = source
            result = store.apply(uid, update, now)
            if result.get("result") in ("created", "changed"):
                changes.append(result)
        return changes

    async def _state_retire_memories(self, uid, change):
        """状态变了：把旧状态相关的旧记忆标 superseded，历史仍保留。"""
        new = change.get("new") or {}
        if new.get("topic") != "employment" or new.get("slot") != "status":
            return 0
        old = change.get("old") or {}
        old_value = str(old.get("value") or change.get("previous_value") or "")
        new_value = str(new.get("value") or "")
        inferred = False
        if not old_value and new_value in ("employed", "unemployed", "student"):
            # 第一次就知道「已入职/已离职」：旧记忆里那些「面试/找工作」也该退休
            old_value = "seeking"
            inferred = True
        old_words = _RETIRE_WORDS.get(old_value, ())
        if not old_words:
            return 0
        rows = await self._data_call("list_memories", self._data_bot_id(), uid, 500)
        if not rows:
            return 0
        retired = 0
        for row in rows:
            if not isinstance(row, dict):
                continue
            if str(row.get("status") or "active") != "active":
                continue
            # 日记/里程碑是「那天发生过什么」的历史，不退休；
            # 正常对话里由 filter_memories 挡住，他明确问面试时仍可召回。
            if str(row.get("kind") or "") in ("daily_digest", "milestone", "his_day",
                                               "diary", "summary"):
                continue
            content = str(row.get("content") or "")
            if not content or not any(word in content for word in old_words):
                continue
            memory_id = row.get("id")
            if not memory_id:
                continue
            try:
                ok = await self._data_call("mark_superseded",
                                           self._data_bot_id(), memory_id)
            except Exception:
                ok = False
            if ok:
                retired += 1
        if retired:
            if inferred:
                try:
                    self._state_store().set_previous(
                        uid, "employment", "status", old_value)
                    self._state_store().record_history(
                        uid, "employment", "status", old_value, new_value,
                        reason="inferred_from_old_memories",
                        evidence="旧记忆里有面试/找工作",
                    )
                except Exception:
                    pass
            logger.info("[amo] 旧状态记忆已退休：%s %s→%s，%d 条"
                        % (uid, old_value or "?", new_value or "?", retired))
        return retired

    async def _state_bootstrap(self):
        """启动时给最近私聊过的人补一次当前状态（已有状态就跳过）。"""
        if not self.cfg_bool("memory_state_enabled", True):
            return
        if not self.cfg_bool("memory_state_bootstrap", True):
            return
        try:
            users = self.db.active_profiles(time.time() - 7 * 86400, limit=5)
        except Exception:
            users = []
        for user in users or []:
            uid = str(user.get("uid") or "").strip()
            if not uid:
                continue
            try:
                if self._state_snapshot(uid):
                    continue
                profile = self.db.get_profile(uid) or {}
                home = str(profile.get("private_umo") or "").strip()
                if not home:
                    continue
                await self._state_refresh(uid, home, reason="bootstrap", force=True)
            except Exception as exc:
                logger.debug("[amo] 状态自举失败（%s）: %s" % (uid, exc))


#: 强信号：一出现就立刻安排状态抽取（不等 5 分钟）
_STRONG_STATE_RE = re.compile(
    r"(面试|入职|辞职|离职|失业|录用|offer|试用期|转正|搬家|搬去|搬到|"
    r"分手|复合|结婚|住院|手术|换工作|换城市|不干了|被开了|被炒了|"
    r"找到工作|跳槽|转行|下岗|待业)"
)

#: 陈述句标记：没有这些词的「面试/工作」多半是在问别人或问 Amo
_STATE_STATEMENT_RE = re.compile(
    r"(我|俺|本人|已经|刚|今天|昨天|现在|正在|完了|结束了|通过了|没通过|"
    r"入职了|上班了|辞职了|要去|准备|明天|后天|下周|不干了|被开了|被炒了|"
    r"找到工作|跳槽|转行|下岗|待业)"
)

#: 弱信号：私聊/恋人，最多 5 分钟一次
_WEAK_STATE_RE = re.compile(
    r"(上班|下班|加班|公司|工作|项目|生病|感冒|发烧|食堂|出差|"
    r"开学|放假|实习|住在|搬到|城市)"
)


__all__ = [
    "MIN_CONFIDENCE", "STATE_RENDER_BUDGET", "STATE_SCHEMA",
    "STATE_EXTRACT_SYSTEM", "build_state_prompt",
    "ensure_state_schema", "StateStore", "normalize_update",
    "render_state", "filter_memories", "MemoryStateMixin",
]
