# AKC 本地知识检索与资料导入

## 目标

AKC 是 Terminal 唯一的知识库，位置为 AstrBot 本机数据目录下的
`plugin_data/Astrbot_Amo_knowledge/knowledge.db`。本地检索不请求云端搜索、
远程 Embedding、OCR 或 LLM。聊天正常生成回复时仍会调用主聊天模型；本地检索只保证
**不额外产生一次检索模型调用**。

## 聊天检索流程

1. ContextMixin 用规则判断当前消息是否像知识问题。短闲聊、个人经历回忆不触发。
2. 触发时在线程池调用 KnowledgeBridge.retrieve。
3. Retriever 使用 SQLite FTS5 trigram；中文可直接检索，短词按现有规则回退 LIKE。
4. 只取 active / unverified 记录，并按当前会话的作用域授权过滤。
5. 命中资料经过 sanitize_for_injection 和 <knowledge-data> 边界包装。
6. 本地未命中时只查内置离线来源目录（课程、历史、地理、统计、法律、生活安全、科学、计算机、文化），返回可下载的权威入口和检索方法；不会自动联网。
7. 作为独立的 `【知识资料】` 上下文层注入，单独占 6% 默认预算，不挤占个人记忆和最近聊天。

私聊只可读取全局知识与当前用户自己的私有知识；群聊只可读取全局知识与当前群知识。
群聊绝不读取发言者的私聊知识。个人经历与关系记忆继续走原有记忆系统，不由百科知识覆盖。

## 离线导入本地资料

支持 TXT、Markdown、HTML、XML、CSV、JSON、DOCX、EPUB，以及安装 pypdf 后的文本型 PDF。
解析、切块、哈希、去重、索引全部在本机完成。原文件保存在 AKC 的 attachments 目录，
每个知识块写入 knowledge_entries，并记录文件 SHA-256、文件名、解析器、页码/章节、
块序号和字符偏移。状态默认 unverified，不因导入动作自动变成已核实事实。

在 Terminal 插件根目录执行：

```bash
# 导入世界地理资料
python -m amo_core.knowledge.document_import /path/to/geography   --category world --topic geography

# 导入历史资料
python -m amo_core.knowledge.document_import /path/to/history.pdf   --category history --topic world-history

# 导入生活常识
python -m amo_core.knowledge.document_import /path/to/everyday-life   --category general --topic everyday-life
```

安装 PDF 本地文本解析依赖：

```bash
pip install -r requirements.txt
```

扫描版 PDF 目前会明确提示 `scanned_pdf_requires_local_ocr`，不会上传云端 OCR。
后续增加 Tesseract/PaddleOCR 本地 worker，再处理图片型教材。

## 学科与生活资料分类建议

- world：世界地理、国家、城市、地貌、气候、行政区划、交通和基础设施
- history：中国史、世界史、日本史、地方史、历史人物、制度沿革
- science：数学、物理、化学、生物、天文、地球科学
- culture：文学、艺术、音乐、语言、民俗、宗教史与文化史
- social：法律基础、经济、社会制度、公共服务
- skill：烹饪、清洁、维修、种植、手工、办公与计算机操作
- general：家庭生活、食品保存、衣物护理、出行、安全、常用常识

## 认知与表达边界

本地命中只提供证据，不等于已经理解。LLM 可以在正常聊天调用中解释证据、联系已有知识、
举新例子并说明不确定性；不得把来源原文当作自己的经历，也不得伪称亲自读过未导入的书。
资料不足时应明确说不知道，不能用数据库没有收录推断现实世界不存在。


## 本地未命中时如何获取

`amo_core/knowledge/source_catalog.py` 是离线来源目录。它按固定关键词选择课程、历史、地理、统计、法律、生活安全、科学、计算机和文化等领域的资料入口，并给出版本、日期、口径和交叉核验方法。它不执行 HTTP 请求，也不把来源目录伪装成答案证据。

推荐流程：从来源目录选择官方/专业网站，在运维机或有网络的受控设备上手动下载公开资料；把原文件放入服务器本地导入目录，再执行离线导入器。导入后，聊天只检索本地 SQLite。资料更新由管理员显式导入新版本，保留旧版本和来源信息。
