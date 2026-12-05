# 共享知识库接入

## 数据归属

Terminal 的可复用知识统一写入共享 PostgreSQL 数据平台，不再由 KnowledgeBridge 初始化或写入本地 SQLite。Terminal 的知识域为 `knowledge.general`；五个模块通过 SDK 兼容层分别写入 `module.terminal`、`module.finance`、`module.relationship`、`module.medical`、`module.market`。

0–25 岁人生经历与人格资料属于独立的 `life_history` / `persona` 域，不混入通用知识库。

## 配置

运行环境提供：

- `AMO_DATA_API_URL`
- `AMO_DATA_API_TOKEN`
- `AMO_DATA_OWNER_ENTITY_ID`
- `AMO_KNOWLEDGE_MODULES=1`（或插件配置 `enable_knowledge_module=true`）

`enable_knowledge_learn` 控制 Terminal 通用知识学习；`AMO_KNOWLEDGE_DISABLE=1` 可全局关闭。SDK 或配置缺失时失败关闭，不回退创建本地 SQLite 数据库。

Terminal 服务凭据仅授予 `data:read`、`data:read:private`、`data:read:domain:knowledge`、`data:write:memory`、`data:write:domain:knowledge` 等所需最小权限。

## 学习与检索边界

- 只收可复用的技术、科学、历史、文化、语言和技能知识。
- 人物私事、个人状态、家庭关系、健康隐私等不进入通用知识域。
- 群聊知识在群实体和群权限映射完成前不写入、不检索，避免把群内容混入私聊。
- 学习在后台队列执行，最多重试两次；HTTP 故障不阻塞聊天。
- 只有私聊中像知识查询的问题才触发检索；每次最多 3 条、约 520 字符。
- 检索结果带有“已确认 / 来源观察 / 待核验 / 推断”等状态标签。待核验内容只能作为线索，不能直接表述为事实。
- 所有写入带来源引用和幂等键；同一内容重复到达不会重复创建记录。

## 旧 AKC SQLite 数据

原 `amo_core/knowledge` 包及服务器已有的 `knowledge.db` 暂作为待审计遗留资产保留；新的 KnowledgeBridge 不再初始化、写入或检索它。删除旧文件前必须先检查线上实际文件、导出来源和验证状态，并完成可回滚的 PostgreSQL 导入；本 PR 不触碰服务器文件，也不删除历史数据库。
