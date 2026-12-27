"""Daemon & config validation domain message catalog (`zh` / `en`)."""

from __future__ import annotations

MESSAGES: dict[str, dict[str, str]] = {
    "config.label.language": {
        "zh": "界面语言",
        "en": "UI language",
    },
    "config.err.language_invalid": {
        "zh": 'language 只能是 "auto"、"zh" 或 "en"',
        "en": 'language must be "auto", "zh", or "en"',
    },
}
