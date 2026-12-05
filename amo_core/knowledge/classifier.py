# -*- coding: utf-8 -*-
"""Compatibility re-export; pure rules now live outside the legacy SQLite package."""

from ..knowledge_rules import *  # noqa: F401,F403
from ..knowledge_rules import __all__
