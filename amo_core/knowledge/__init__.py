# -*- coding: utf-8 -*-
"""AKC —— Amo Knowledge Center（自主学习知识中心）。

分层（谁也别越界）：

    enums.py      枚举唯一真源          ← schema 的 CHECK 由它生成
    schema.py     13 张表 + 索引        ← 不含业务语义
    migrations.py 版本化迁移链          ← 只能追加，不许改已发布的
    database.py   连接/事务/完整性      ← WAL、外键、busy_timeout
    models.py     一条知识/一个来源的形状
    manager.py    生命周期：初始化、迁移、备份、健康检查

AKC 已包含本地 SQLite 存储、版本迁移、来源/关系/冲突、学习引擎与 FTS5 trigram 检索。
所有业务模块只经 ``KnowledgeService`` 访问，不允许直接摸 ``manager.db``；
聊天上下文由 ``KnowledgeBridge`` 显式调用本地检索，不请求云端搜索或 Embedding API。

用法（P2 之后才会真正被插件调用）::

    from amo_core.knowledge import KnowledgeManager

    manager = KnowledgeManager()
    if manager.init() is KnowledgeDBState.READY:
        ...
"""

from __future__ import annotations

from .database import (
    DB_NAME,
    DEFAULT_DIR_NAME,
    LAYOUT_SUBDIRS,
    KnowledgeDB,
    astrbot_data_root,
    ensure_layout,
    now_ms,
    resolve_data_dir,
    resolve_db_path,
)
from .enums import (
    ENUM_REGISTRY,
    KnowledgeAccessAction,
    KnowledgeAuthority,
    KnowledgeCategory,
    KnowledgeConflictStatus,
    KnowledgeConflictType,
    KnowledgeDBState,
    KnowledgeOperation,
    KnowledgeProtection,
    KnowledgeRelationType,
    KnowledgeScope,
    KnowledgeSourceType,
    KnowledgeStatus,
    LearningEventType,
    LearningTaskStatus,
    VerificationLevel,
    coerce,
    values,
)
from .manager import KnowledgeManager
from .migrations import (
    HEAD_VERSION,
    MIGRATIONS,
    Migration,
    MigrationError,
    checksum,
    pending,
    target_version,
    validate_chain,
)
from .models import KnowledgeEntry, hash_content, new_id, new_source_row
from .errors import (
    KnowledgeError,
    KnowledgeUnavailable,
    NotFound,
    ProtectionError,
    ScopeDenied,
    ValidationError,
)
from .protection_guard import ProtectionGuard
from .repository import KnowledgeRepository
from .scope_guard import ScopeGrant, ScopeGuard
from .service import KnowledgeService
from .learning_engine import LearningEngine
from .scheduler import LearningScheduler, RetryPolicy
from .retriever import Retriever, package, sanitize_for_injection
from .document_import import extract_sections, import_file, import_paths

__all__ = [
    "DB_NAME",
    "DEFAULT_DIR_NAME",
    "ENUM_REGISTRY",
    "HEAD_VERSION",
    "LAYOUT_SUBDIRS",
    "MIGRATIONS",
    "KnowledgeAccessAction",
    "KnowledgeAuthority",
    "KnowledgeCategory",
    "KnowledgeConflictStatus",
    "KnowledgeConflictType",
    "KnowledgeDB",
    "KnowledgeDBState",
    "KnowledgeEntry",
    "KnowledgeManager",
    "KnowledgeRepository",
    "KnowledgeService",
    "LearningEngine",
    "LearningScheduler",
    "RetryPolicy",
    "Retriever",
    "package",
    "sanitize_for_injection",
    "extract_sections",
    "import_file",
    "import_paths",
    "KnowledgeError",
    "KnowledgeUnavailable",
    "NotFound",
    "ProtectionError",
    "ProtectionGuard",
    "ScopeDenied",
    "ScopeGrant",
    "ScopeGuard",
    "ValidationError",
    "KnowledgeOperation",
    "KnowledgeProtection",
    "KnowledgeRelationType",
    "KnowledgeScope",
    "KnowledgeSourceType",
    "KnowledgeStatus",
    "LearningEventType",
    "LearningTaskStatus",
    "Migration",
    "MigrationError",
    "VerificationLevel",
    "astrbot_data_root",
    "checksum",
    "coerce",
    "ensure_layout",
    "hash_content",
    "new_id",
    "new_source_row",
    "now_ms",
    "pending",
    "resolve_data_dir",
    "resolve_db_path",
    "target_version",
    "validate_chain",
    "values",
]
