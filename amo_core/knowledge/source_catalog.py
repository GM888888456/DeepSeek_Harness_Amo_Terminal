# -*- coding: utf-8 -*-
"""离线资料获取目录：只保存来源入口和检索方法，不在聊天时访问网络。"""

from __future__ import annotations



SOURCE_ROUTES = (
    {
        "id": "cn_curriculum",
        "keywords": ("教科书", "教材", "课程", "课本", "教学大纲", "中小学", "高考"),
        "title": "中国课程与教材",
        "strategy": "先确定学段、年级、学科和教材版本，再定位章节与知识点；教材用于课程框架，事实仍需按主题核对。",
        "sources": (
            ("国家中小学智慧教育平台", "https://basic.smartedu.cn/"),
            ("中华人民共和国教育部", "https://www.moe.gov.cn/"),
            ("中国国家图书馆", "https://www.nlc.cn/"),
        ),
    },
    {
        "id": "jp_curriculum",
        "keywords": ("日本教材", "日本课程", "文部科学省", "日本学校", "日本教育"),
        "title": "日本课程与教材",
        "strategy": "按学年、学科和学习指导要领版本定位；历史和社会课程要区分课程叙述与史料研究。",
        "sources": (
            ("日本文部科学省", "https://www.mext.go.jp/"),
            ("日本国立国会图书馆", "https://www.ndl.go.jp/"),
        ),
    },
    {
        "id": "cn_history",
        "keywords": ("中国历史", "中国史", "朝代", "历史事件", "历史人物", "历史", "史料"),
        "title": "中国历史与史料",
        "strategy": "先建立时间线，再查原始文献、档案和学术研究；区分史实、史料记载与后世解释。",
        "sources": (
            ("中国国家图书馆", "https://www.nlc.cn/"),
            ("中国第一历史档案馆", "https://www.fhac.com.cn/"),
            ("中国社会科学院", "https://www.cass.cn/"),
        ),
    },
    {
        "id": "world_history",
        "keywords": ("世界历史", "世界史", "欧洲史", "亚洲史", "古代文明", "世界史事件"),
        "title": "世界历史与跨国史料",
        "strategy": "按地区和时期拆分问题，优先国家档案馆、大学图书馆、博物馆目录及同行评审研究，交叉比较不同叙事。",
        "sources": (
            ("联合国教科文组织", "https://www.unesco.org/"),
            ("美国国会图书馆", "https://www.loc.gov/"),
            ("大英图书馆", "https://www.bl.uk/"),
        ),
    },
    {
        "id": "geography",
        "keywords": ("地理", "地形", "山脉", "河流", "气候", "行政区", "国家边界", "地图", "经纬度"),
        "title": "地理、地图与行政区划",
        "strategy": "先确认地图日期、比例尺和行政区划口径；自然地理查地理测绘与气象机构，人文地理再对照统计资料。",
        "sources": (
            ("中国自然资源部", "https://www.mnr.gov.cn/"),
            ("联合国地理空间信息", "https://www.un.org/geospatial/"),
            ("日本国土地理院", "https://www.gsi.go.jp/"),
        ),
    },
    {
        "id": "statistics",
        "keywords": ("人口", "统计", "GDP", "数据", "比例", "排名", "面积", "出生率"),
        "title": "官方统计数据",
        "strategy": "记录统计年份、指标定义、单位、地域范围和修订日期，不混用不同口径。",
        "sources": (
            ("中国国家统计局", "https://www.stats.gov.cn/"),
            ("日本统计局", "https://www.stat.go.jp/"),
            ("世界银行数据", "https://data.worldbank.org/"),
        ),
    },
    {
        "id": "law",
        "keywords": ("法律", "法规", "条例", "劳动法", "民法", "刑法", "政策"),
        "title": "法律与政策原文",
        "strategy": "先确定适用国家/地区和生效日期，查现行法条及修订记录；新闻解读不能替代法律原文。",
        "sources": (
            ("国家法律法规数据库", "https://flk.npc.gov.cn/"),
            ("中国政府网", "https://www.gov.cn/"),
            ("日本 e-Gov 法令检索", "https://elaws.e-gov.go.jp/"),
        ),
    },
    {
        "id": "everyday_life",
        "keywords": ("生活常识", "生活小常识", "家务", "衣物护理", "租房", "家电", "水电", "日常用品", "消费维权", "礼仪"),
        "title": "日常生活与家庭常识",
        "strategy": "按具体场景拆分：食品、衣物、清洁、家电、租住、消费和公共服务；优先查产品说明书、监管部门指南和当地公共服务说明。",
        "sources": (
            ("中国市场监督管理总局", "https://www.samr.gov.cn/"),
            ("中国政府网", "https://www.gov.cn/"),
            ("世界卫生组织", "https://www.who.int/"),
        ),
    },
    {
        "id": "life_safety",
        "keywords": ("急救", "食品安全", "保存", "过期", "清洁", "消防", "安全", "健康常识"),
        "title": "生活安全与公共健康",
        "strategy": "优先使用本地政府监管部门和公共卫生机构的现行指南；记录发布日期，区分一般常识与个体医疗建议。",
        "sources": (
            ("世界卫生组织", "https://www.who.int/"),
            ("中国国家卫生健康委员会", "https://www.nhc.gov.cn/"),
            ("中国市场监督管理总局", "https://www.samr.gov.cn/"),
        ),
    },
    {
        "id": "science",
        "keywords": ("物理", "化学", "生物", "数学", "天文", "科学", "实验", "公式"),
        "title": "自然科学与基础课程",
        "strategy": "基础概念先按教材体系建立前置知识，再用大学公开课程、综述和原始实验核对；保留单位、条件和假设。",
        "sources": (
            ("MIT OpenCourseWare", "https://ocw.mit.edu/"),
            ("国家中小学智慧教育平台", "https://basic.smartedu.cn/"),
            ("日本文部科学省", "https://www.mext.go.jp/"),
        ),
    },
    {
        "id": "computing",
        "keywords": ("计算机", "编程", "Python", "数据库", "网络", "软件", "操作系统"),
        "title": "计算机与工程技术",
        "strategy": "基础原理使用课程和教材；具体 API、软件版本和硬件操作以对应版本的官方文档为准。",
        "sources": (
            ("Python 官方文档", "https://docs.python.org/3/"),
            ("PostgreSQL 官方文档", "https://www.postgresql.org/docs/"),
            ("MIT OpenCourseWare", "https://ocw.mit.edu/"),
        ),
    },
    {
        "id": "culture",
        "keywords": ("文学", "诗词", "语言", "民俗", "习俗", "艺术", "音乐", "文化"),
        "title": "文学、语言与文化",
        "strategy": "保留作品原文、作者、年代、版本和文化语境；文学解释允许多种观点，不把一种解读说成唯一答案。",
        "sources": (
            ("中国国家图书馆", "https://www.nlc.cn/"),
            ("日本国立国会图书馆", "https://www.ndl.go.jp/"),
            ("联合国教科文组织", "https://www.unesco.org/"),
        ),
    },
)


def find_source_routes(query: str, limit: int = 3) -> list[dict]:
    """按固定关键词路由选出离线资料获取入口，不执行任何 HTTP 请求。"""
    text = str(query or "").strip().lower()
    if not text:
        return []
    ranked = []
    for route in SOURCE_ROUTES:
        score = sum(2 if len(word) >= 3 else 1 for word in route["keywords"] if word.lower() in text)
        if score:
            ranked.append((score, route))
    ranked.sort(key=lambda item: (-item[0], item[1]["id"]))
    return [dict(route) for _, route in ranked[:max(1, min(5, int(limit)))]]


def render_source_routes(query: str, limit: int = 3) -> str:
    routes = find_source_routes(query, limit=limit)
    if not routes:
        return ""
    lines = [
        "【本地知识库未命中】以下仅为可获取资料的来源目录，不是已核实的答案证据。",
        "可从这些官方/专业入口下载资料，保存到本机后用 AKC 离线导入器建立索引：",
    ]
    for route in routes:
        lines.append("- %s：%s" % (route["title"], route["strategy"]))
        for name, url in route["sources"]:
            lines.append("  - %s：%s" % (name, url))
    lines.append("没有实际读取并核对资料前，不得声称已经查证；不要把来源目录当作事实证据。")
    return "\n".join(lines)
