"""Tests for WebUI dynamic pages bilingualization (Phase 2a-1)."""

from __future__ import annotations

from html.parser import HTMLParser
from io import BytesIO
import json
import re
import subprocess
import threading

import pytest

from notemanager import config_editor_page, i18n, web
from notemanager.daemon import NoteManagerDaemon


_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


class _VisibleTextExtractor(HTMLParser):
    """Extract visible text and user-facing attributes (`title`, `placeholder`, `aria-label`) outside `<script>`/`<style>`."""

    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self.chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in ("script", "style"):
            self._skip_depth += 1
            return
        for k, v in attrs:
            if k.lower() in ("title", "placeholder", "aria-label") and v:
                self.chunks.append(v)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in ("script", "style") and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0 and data.strip():
            self.chunks.append(data.strip())


def _visible_text(html: str) -> str:
    parser = _VisibleTextExtractor()
    parser.feed(html)
    return "\n".join(parser.chunks)


def _fake_daemon(*, lang: str = "en"):
    fake = object.__new__(NoteManagerDaemon)
    fake._lock = threading.Lock()
    fake._observers = {}
    fake.config = {"language": lang}
    fake._stale_dirs_lock = threading.Lock()
    fake._stale_dirs = {}
    fake.current_language = lambda accept_language=None: lang
    fake.get_pending_config_changes = lambda: {
        "changed": False,
        "fields": [],
        "error": None,
    }
    return fake


def test_console_panel_english_has_no_untranslated_cjk(tmp_path):
    proj = tmp_path / "notes"
    (proj / ".NoteManager").mkdir(parents=True)
    (proj / ".NoteManager" / "status.json").write_text(
        json.dumps(
            {
                "file_count": 12,
                "label_count": 4,
                "dtag_count": 2,
                "index_count": 7,
                "last_build": "2026-04-20 12:00:00",
            }
        ),
        encoding="utf-8",
    )
    fake = _fake_daemon(lang="en")
    fake._observers = {str(proj): str(proj)}
    fake.config["default_project"] = str(proj)
    fake._stale_dirs = {str(proj): "source files modified"}

    html = web._render_panel(fake, lang="en")
    assert '<html lang="en">' in html
    visible = _visible_text(html)
    assert "Getting Started in 3 Steps" in visible
    assert "Watched Directories" in visible
    assert "Needs rebuild" in visible
    assert "Default" in visible
    assert "12 files, 4 refs, 2 doc tags, 7 index terms" in visible
    assert not _CJK_RE.search(visible), f"Unexpected CJK in English console: {visible}"


def test_pending_and_stale_banners_english_have_no_untranslated_cjk():
    fake = _fake_daemon(lang="en")
    fake.get_pending_config_changes = lambda: {
        "changed": True,
        "fields": ["port", "web_port"],
        "running": {"port": 19832, "web_port": 19833},
        "file": {"port": 19999},
        "file_edited": True,
        "error": None,
    }
    pending_html = web._pending_config_banner(fake, lang="en")
    pending_text = _visible_text(pending_html)
    assert "Startup parameters come from the launch command" in pending_text
    assert "TCP port: running 19832, config 19999" in pending_text
    assert "Apply live settings (nmr reload)" in pending_text
    assert not _CJK_RE.search(pending_text), pending_text

    stale_html = web._stale_banner_html("/tmp/notes", "renderer assets updated", lang="en")
    stale_text = _visible_text(stale_html)
    assert "Page may be out of date" in stale_text
    assert "Rebuild now" in stale_text
    assert "Refresh page" in stale_text
    assert not _CJK_RE.search(stale_text), stale_text


def test_temp_index_english_has_no_untranslated_cjk():
    fake = _fake_daemon(lang="en")
    fake.list_temp_views = lambda limit=None: [
        {
            "key": "abc123",
            "title": "Design Spec",
            "url": "/temp/abc123.html",
            "source_path": "/tmp/spec.md",
            "source_exists": False,
            "open": False,
            "rendered_at": 1700000000,
        },
        {
            "key": "def456",
            "title": "Live Note",
            "url": "/temp/def456.html",
            "source_path": "/tmp/live.rst",
            "source_exists": True,
            "open": True,
            "rendered_at": 1700000100,
        },
    ]

    handler = object.__new__(web.WebHandler)
    handler.daemon_ref = fake
    handler.headers = {}
    captured: list[str] = []
    handler._send_html = lambda h: captured.append(h)

    handler._serve_temp_index()
    assert len(captured) == 1
    visible = _visible_text(captured[0])
    assert "Temporary Pages" in visible
    assert "2 total · 1 missing source · 1 currently open" in visible
    assert "Source missing" in visible
    assert "Currently open" in visible
    assert "Delete record" in visible
    assert not _CJK_RE.search(visible), visible


def test_config_editor_dom_translates_to_english_in_place():
    """Verify every `data-i18n*` node in `/config` resolves to an English entry in `nm-i18n.js`."""
    raw_html = config_editor_page.render()
    injected = web._inject_html_lang_and_boot(raw_html, lang="en")
    assert '<html lang="en">' in injected
    assert 'window.NM_LANG="en";' in injected

    # Extract every data-i18n* key referenced in config_editor_page.py and verify in Node against nm-i18n.js
    keys = set(
        re.findall(
            r'data-i18n(?:-(?:title|placeholder|aria-label))?="([^"]+)"',
            raw_html,
        )
    )
    assert len(keys) >= 45

    script = f"""
global.window = {{ NM_LANG: 'en' }};
global.document = {{
  readyState: 'complete',
  documentElement: {{ getAttribute: () => 'en', setAttribute: () => {{}} }},
  querySelectorAll: () => [],
  addEventListener: () => {{}}
}};
global.navigator = {{ language: 'en-US' }};
require('./notemanager/renderer/assets/nm-i18n.js');
const keys = {json.dumps(sorted(keys))};
const missing = [];
const untranslated = [];
for (const k of keys) {{
  const entry = window.NmI18n.catalog[k];
  if (!entry) {{
    missing.push(k);
    continue;
  }}
  const val = window.NmI18n.t(k);
  // Only `web.config.language.zh` intentionally displays "简体中文 (Chinese)" so Chinese users can find their language!
  if (k !== 'web.config.language.zh' && /[\\u4e00-\\u9fff]/.test(val)) {{
    untranslated.push([k, val]);
  }}
}}
if (missing.length || untranslated.length) {{
  console.error(JSON.stringify({{ missing, untranslated }}));
  process.exit(1);
}}
"""
    proc = subprocess.run(
        ["node", "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
