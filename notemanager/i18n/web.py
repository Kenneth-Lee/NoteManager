"""Web server dynamic pages domain message catalog (`zh` / `en`)."""

from __future__ import annotations

MESSAGES: dict[str, dict[str, str]] = {
    "web.config.language.label": {
        "zh": "界面语言",
        "en": "UI Language",
    },
    "web.config.language.auto": {
        "zh": "自动（跟随系统 Locale）",
        "en": "Auto (follow system locale)",
    },
    "web.config.language.zh": {
        "zh": "简体中文",
        "en": "简体中文 (Chinese)",
    },
    "web.config.language.en": {
        "zh": "English",
        "en": "English",
    },
    "web.config.language.hint": {
        "zh": "仅控制 CLI、WebUI 界面元素与内置帮助的显示语言，保存后立即对所有打开的页面生效；不影响笔记正文内容的中英文渲染、排版与搜索。",
        "en": "Controls CLI, WebUI chrome, and built-in help language (takes effect immediately across open tabs without rebuilding); note content rendering, typography, and search remain unaffected.",
    },
}
