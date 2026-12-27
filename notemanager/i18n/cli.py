"""CLI domain message catalog (`zh` / `en`)."""

from __future__ import annotations

MESSAGES: dict[str, dict[str, str]] = {
    "cli.app.description": {
        "zh": "本地笔记管理工具",
        "en": "Local note manager with CLI daemon and WebUI",
    },
    "cli.status.field.language": {
        "zh": "界面语言",
        "en": "UI language",
    },
}
