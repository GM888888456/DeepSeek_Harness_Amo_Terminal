# -*- coding: utf-8 -*-
"""Deprecated shared-path alias for the independent AKC HTTP client.

Kept only for old Terminal imports. It no longer initializes KnowledgeManager,
SQLite, or imports amo_core.knowledge.
"""
from amo_data_client.compat import (
    SHIM_VERSION,
    KnowledgeLink,
    available,
    counters,
    get_link,
    remember,
    search,
    stats,
)

SHIM_SOURCE = "akc_http"
__all__ = [
    "SHIM_VERSION", "SHIM_SOURCE", "KnowledgeLink", "available",
    "counters", "get_link", "remember", "search", "stats",
]
