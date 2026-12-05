#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate the five independent AKC HTTP compatibility shims.

The generated plugin entrypoints import the installed amo_data_client SDK.
They never locate or import the Terminal plugin directory or its SQLite code.
"""
from __future__ import annotations

import os
import sys
import time

PLUGINS_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TARGETS = (
    "DeepSeek_Harness_Amo_Terminal",
    "DeepSeek_Harness_Amo_Finance",
    "DeepSeek_Harness_Amo_Relationship",
    "DeepSeek_Harness_Amo_Medical",
    "DeepSeek_Harness_Amo_Market",
)
FILE_NAME = "knowledge_link.py"

TEMPLATE = '''# -*- coding: utf-8 -*-
"""Generated AKC HTTP compatibility entrypoint.

This module deliberately has no filesystem dependency on the Terminal plugin.
Install the shared amo-data-client SDK in the AstrBot runtime and configure
AMO_DATA_API_URL / AMO_DATA_API_TOKEN / AMO_DATA_OWNER_ENTITY_ID.
"""
from __future__ import annotations

import logging as _logging

_LOG = _logging.getLogger(__name__)

try:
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
except Exception as _error:
    SHIM_VERSION = 2
    SHIM_SOURCE = "fallback"
    _WHY = "amo_data_client SDK unavailable: %s: %s" % (
        type(_error).__name__, _error
    )
    _LOG.warning("[%s] AKC bridge disabled: %s", __name__, _WHY)

    class KnowledgeLink:
        def __init__(self, plugin=None, module="terminal", logger=None):
            self.plugin = plugin
            self.module = str(module or "terminal")
            self.logger = logger or _LOG

        def enabled(self):
            return False

        def available(self):
            return False

        def remember(self, text, **kwargs):
            return {"ok": False, "status": "fallback", "reason": _WHY}

        def search(self, query, **kwargs):
            return {"ok": False, "items": [], "text": "", "reason": _WHY}

        def stats(self):
            return {"ok": False, "reason": _WHY}

    def get_link(plugin=None, module="terminal", logger=None):
        return KnowledgeLink(plugin, module, logger)

    def remember(text, **kwargs):
        return {"ok": False, "status": "fallback", "reason": _WHY}

    def search(query, **kwargs):
        return {"ok": False, "items": [], "text": "", "reason": _WHY}

    def available(plugin=None, module="terminal"):
        return False

    def stats(plugin=None, module="terminal"):
        return {"ok": False, "reason": _WHY}

    def counters():
        return {}

__all__ = [
    "SHIM_VERSION", "SHIM_SOURCE", "KnowledgeLink", "available",
    "counters", "get_link", "remember", "search", "stats",
]
'''


def main(argv: list[str]) -> int:
    check = "check" in argv[1:] or "--check" in argv[1:]
    written: list[str] = []
    same: list[str] = []
    missing: list[str] = []

    for plugin in TARGETS:
        folder = os.path.join(PLUGINS_ROOT, plugin)
        if not os.path.isdir(folder):
            missing.append(plugin)
            continue

        path = os.path.join(folder, FILE_NAME)
        old = ""
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as handle:
                old = handle.read()

        if old == TEMPLATE:
            same.append(plugin)
            continue
        if check:
            written.append(plugin + " (out of date)")
            continue

        if old:
            backup = "%s.bak.shim.%s" % (
                path, time.strftime("%Y%m%d-%H%M%S")
            )
            with open(backup, "w", encoding="utf-8") as handle:
                handle.write(old)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(TEMPLATE)
        written.append(plugin)

    if check:
        print("Needs update: %s" % (", ".join(written) or "none"))
    else:
        print("Written: %s; already current: %s" % (
            ", ".join(written) or "none",
            ", ".join(same) or "none",
        ))
    if missing:
        print("Missing plugin folders: %s" % ", ".join(missing))
    return 1 if check and written else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
