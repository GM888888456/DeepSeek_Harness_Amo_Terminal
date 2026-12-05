# -*- coding: utf-8 -*-
"""不调用模型的本地知识问题路由规则。"""

from __future__ import annotations

import re


_PERSONAL_OR_EPHEMERAL = re.compile(
    r"(你记得我|我之前说|我之前告诉过你|我以前告诉过你|我刚才说|我们上次|昨天我|前天我|刚才你|你上次说|我跟你说过|我说过"
    r"|你怎么样|最近怎么样|吃饭了吗|睡了吗|在干嘛|天气|气温|下雨|几点)"
)

_KNOWLEDGE_TERMS = (
    "什么是", "是什么", "什么", "怎么", "如何", "为什么", "为何",
    "哪儿", "哪里", "在哪", "哪个", "哪些", "哪一年", "什么时候",
    "多少", "区别", "原理", "历史", "地理", "常识", "知识", "教科书",
    "教材", "科普", "介绍", "解释", "定义", "含义", "原因", "步骤",
    "做法", "保存", "清洗", "烹饪", "做饭", "家务", "维修", "急救",
    "法律", "物理", "数学", "化学", "生物", "计算机", "文化", "习俗",
    "传统", "语法", "可以吗", "能不能", "是否", "谁发明", "谁发现",
)


def knowledge_query_worthy(text: str) -> bool:
    """规则判断是否值得查本地知识；短闲聊和个人回忆不触发。"""
    body = str(text or "").strip()
    if not (3 <= len(body) <= 180):
        return False
    if _PERSONAL_OR_EPHEMERAL.search(body):
        return False
    return any(term in body for term in _KNOWLEDGE_TERMS)
