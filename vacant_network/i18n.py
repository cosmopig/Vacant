"""Tiny language switch for user-facing CLI text: English first, Traditional Chinese when the
locale says zh. Precedence follows POSIX: LC_ALL, then LC_MESSAGES, then LANG; C/POSIX/unset -> English.
`VACANT_LANG=en|zh` overrides (for tests and for people whose locale is not what they read)."""
from __future__ import annotations

import os


def lang() -> str:
    forced = os.environ.get("VACANT_LANG", "").strip().lower()
    if forced in ("en", "zh"):
        return forced
    for k in ("LC_ALL", "LC_MESSAGES", "LANG"):
        v = os.environ.get(k, "").strip()
        if v:
            return "zh" if v.lower().startswith("zh") else "en"
    return "en"


def t(en: str, zh: str) -> str:
    return zh if lang() == "zh" else en
