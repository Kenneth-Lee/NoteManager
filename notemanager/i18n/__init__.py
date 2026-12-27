"""Internationalization (i18n) core for NoteManager (`zh` / `en`).

Resolves the active UI language across CLI, daemon, and Web requests without
external dependencies, and looks up localized interface messages from
side-by-side catalogs (`key -> {"zh": ..., "en": ...}`).
"""

from __future__ import annotations

import locale
import os
import re
from typing import Any, Mapping

from notemanager.i18n import cli as _cat_cli
from notemanager.i18n import daemon as _cat_daemon
from notemanager.i18n import renderer as _cat_renderer
from notemanager.i18n import web as _cat_web

SUPPORTED_LANGS: tuple[str, str] = ("zh", "en")
LANG_MODES: tuple[str, str, str] = ("auto", "zh", "en")

_NEUTRAL_LOCALES = frozenset({"", "c", "c.utf-8", "c.utf8", "posix"})
_PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")

# Process-level language state:
# - _forced_language: explicit override via set_default_language("zh"|"en"), or None
# - _configured_mode: value from config.json ("auto"|"zh"|"en")
_forced_language: str | None = None
_configured_mode: str = "auto"


def _build_merged_catalog() -> tuple[dict[str, dict[str, dict[str, str]]], dict[str, dict[str, str]]]:
    domains: dict[str, dict[str, dict[str, str]]] = {
        "cli": _cat_cli.MESSAGES,
        "daemon": _cat_daemon.MESSAGES,
        "web": _cat_web.MESSAGES,
        "renderer": _cat_renderer.MESSAGES,
    }
    merged: dict[str, dict[str, str]] = {}
    for domain, table in domains.items():
        for key, entry in table.items():
            if key in merged:
                raise RuntimeError(f"Duplicate i18n catalog key '{key}' in domain '{domain}'")
            merged[key] = entry
    return domains, merged


_DOMAIN_CATALOGS, _CATALOG = _build_merged_catalog()


def all_catalogs() -> dict[str, dict[str, dict[str, str]]]:
    """Return domain -> {key: {'zh': ..., 'en': ...}} catalogs (for validation tests)."""
    return _DOMAIN_CATALOGS


def merged_catalog() -> dict[str, dict[str, str]]:
    """Return the combined {key: {'zh': ..., 'en': ...}} message catalog."""
    return _CATALOG


def extract_placeholders(template: str) -> set[str]:
    """Extract `{name}` placeholder names from a message template."""
    return set(_PLACEHOLDER_RE.findall(template or ""))


def _parse_explicit_lang(raw: str) -> str | None:
    """Parse an explicit language code ('zh', 'zh-CN', 'en_US'...) -> 'zh'|'en'|None."""
    s = raw.strip().lower()
    if not s:
        return None
    # Strip encoding / modifier suffixes like '.UTF-8' or '@euro'
    s = s.split(".", 1)[0].split("@", 1)[0].replace("_", "-")
    primary = s.split("-", 1)[0]
    if primary == "zh":
        return "zh"
    if primary == "en":
        return "en"
    return None


def is_valid_lang_mode(value: Any) -> bool:
    """Return True if *value* is a valid config.json `language` setting."""
    if not isinstance(value, str):
        return False
    s = value.strip().lower()
    if s in ("", "auto"):
        return True
    return _parse_explicit_lang(s) is not None


def normalize_lang_mode(value: Any) -> str:
    """Normalize config.json `language` to 'auto', 'zh', or 'en'."""
    if not isinstance(value, str):
        return "auto"
    s = value.strip().lower()
    if not s or s == "auto":
        return "auto"
    parsed = _parse_explicit_lang(s)
    return parsed if parsed is not None else "auto"


def _detect_windows_ui_language() -> str | None:
    """Detect Windows user UI language via Win32 LANGID when POSIX env vars are absent."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        lang_id = int(ctypes.windll.kernel32.GetUserDefaultUILanguage())
        if lang_id:
            # Primary language ID is low 10 bits; LANG_CHINESE == 0x04.
            return "zh" if (lang_id & 0x3FF) == 0x04 else "en"
    except Exception:
        pass
    try:
        loc, _ = locale.getlocale()
        if loc:
            low = loc.lower()
            if low.startswith("chinese") or low.startswith("zh"):
                return "zh"
            return "en"
    except Exception:
        pass
    return None


def detect_system_language(env: Mapping[str, str] | None = None) -> str | None:
    """Detect 'zh' or 'en' from OS locale environment; return None when unset/neutral."""
    environ = os.environ if env is None else env
    for var in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        raw = str(environ.get(var, "") or "").strip()
        if not raw:
            continue
        first = raw.split(":", 1)[0].strip()
        if first.lower() in _NEUTRAL_LOCALES:
            continue
        base = first.split(".", 1)[0].split("@", 1)[0].replace("_", "-").lower()
        if not base or base in _NEUTRAL_LOCALES:
            continue
        primary = base.split("-", 1)[0]
        return "zh" if primary == "zh" else "en"
    if env is None:
        return _detect_windows_ui_language()
    return None


def parse_accept_language(header: str | None) -> str | None:
    """Parse HTTP Accept-Language header by q-weight into 'zh', 'en', or None."""
    if not header or not isinstance(header, str):
        return None
    candidates: list[tuple[float, int, str]] = []
    for idx, part in enumerate(header.split(",")):
        item = part.strip()
        if not item:
            continue
        segments = [seg.strip() for seg in item.split(";")]
        tag = segments[0].lower().replace("_", "-")
        if not tag or tag == "*":
            continue
        q = 1.0
        for param in segments[1:]:
            if param.lower().startswith("q="):
                try:
                    q = float(param[2:].strip())
                except ValueError:
                    q = 0.0
        if q <= 0:
            continue
        candidates.append((q, -idx, tag))
    if not candidates:
        return None
    candidates.sort(reverse=True)
    best_tag = candidates[0][2]
    primary = best_tag.split("-", 1)[0]
    return "zh" if primary == "zh" else "en"


def resolve_language(
    configured: str | None = None,
    *,
    env: Mapping[str, str] | None = None,
    accept_language: str | None = None,
) -> str:
    """Resolve effective UI language ('zh' or 'en').

    Precedence:
      1. NMR_LANG environment variable (if valid 'zh*' or 'en*')
      2. Explicit configured language ('zh' or 'en')
      3. OS locale (zh* -> 'zh', any other explicit locale -> 'en')
      4. HTTP Accept-Language (when OS locale is unset/neutral)
      5. Default fallback 'en'
    """
    environ = os.environ if env is None else env
    env_override = _parse_explicit_lang(str(environ.get("NMR_LANG", "") or ""))
    if env_override is not None:
        return env_override

    mode = normalize_lang_mode(configured)
    if mode in SUPPORTED_LANGS:
        return mode

    sys_lang = detect_system_language(environ)
    if sys_lang is not None:
        return sys_lang

    hdr_lang = parse_accept_language(accept_language)
    if hdr_lang is not None:
        return hdr_lang

    return "en"


def set_configured_language(mode: str | None) -> None:
    """Update the process-wide configured language mode ('auto'|'zh'|'en')."""
    global _configured_mode
    _configured_mode = normalize_lang_mode(mode)


def get_configured_language() -> str:
    """Return the process-wide configured language mode ('auto'|'zh'|'en')."""
    return _configured_mode


def set_default_language(lang: str | None) -> None:
    """Force a specific language ('zh'|'en') for this process, or None to clear."""
    global _forced_language
    if lang is None:
        _forced_language = None
        return
    parsed = _parse_explicit_lang(str(lang))
    _forced_language = parsed


def get_language(*, accept_language: str | None = None) -> str:
    """Return the effective UI language ('zh' or 'en') for the current process."""
    env_override = _parse_explicit_lang(str(os.environ.get("NMR_LANG", "") or ""))
    if env_override is not None:
        return env_override
    if _forced_language in SUPPORTED_LANGS:
        return _forced_language
    return resolve_language(_configured_mode, accept_language=accept_language)


def html_lang_attr(lang: str | None = None) -> str:
    """Return the standard BCP 47 `<html lang="...">` attribute value."""
    effective = _parse_explicit_lang(lang or "") or get_language()
    return "zh-CN" if effective == "zh" else "en"


def t(_key: str, /, *, lang: str | None = None, **kwargs: Any) -> str:
    """Look up localized message *_key* and format `{name}` placeholders."""
    effective = (_parse_explicit_lang(lang) if lang else None) or get_language()
    entry = _CATALOG.get(_key)
    if entry is None:
        text = _key
    else:
        text = entry.get(effective) or entry.get("zh") or entry.get("en") or _key
    if kwargs:
        return text.format(**kwargs)
    return text
