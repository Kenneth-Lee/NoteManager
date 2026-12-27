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


def test_static_page_shell_and_overview_keys_all_present_in_english(tmp_path):
    """Every `data-i18n*` attribute emitted by `wrap_html`, `overview.py`, and `builder.py`
    must exist in `nm-i18n.js` with a non-CJK English translation."""
    from notemanager import builder

    proj = tmp_path / "proj"
    (proj / "alpha").mkdir(parents=True)
    (proj / "index.md").write_text("# Home\n\nWelcome.\n", encoding="utf-8")
    (proj / "alpha" / "index.md").write_text(
        "# Alpha\n\n> Quoted line\n\n```python\nprint(1)\n```\n\n#tag1\n",
        encoding="utf-8",
    )
    (proj / "qf.txt").write_text(
        "alpha/index.md:1:1: warn: sample item\n"
        "alpha/index.md:3:1: error: second item\n",
        encoding="utf-8",
    )
    builder.full_build(proj)
    html_dir = proj / ".NoteManager" / "html"

    combined = "\n".join(
        p.read_text(encoding="utf-8")
        for p in (
            html_dir / "index.html",
            html_dir / "topics.html",
            html_dir / "alpha" / "index.html",
            html_dir / "qf.html",
        )
    )
    keys = sorted(
        set(
            re.findall(
                r'data-i18n(?:-(?:html|title|placeholder|aria-label))?="([^"]+)"',
                combined,
            )
        )
    )
    assert len(keys) >= 55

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
const keys = {json.dumps(keys)};
const missing = [];
const cjk = [];
for (const k of keys) {{
  if (!window.NmI18n.catalog[k]) {{
    missing.push(k);
    continue;
  }}
  const v = window.NmI18n.t(k, {{ name: 'alpha', dir: 'alpha', path: '/a.md', title: 'Alpha', project: 'proj', docs: 2, sections: 3, dirs: 1, chapters: 4, tags: 1, indices: 0, links: 1, topics: 2, inlinks: 1, n: 2, src: 'd.drawio' }});
  if (/[\\u4e00-\\u9fff]/.test(v)) {{
    cjk.push([k, v]);
  }}
}}
if (missing.length || cjk.length) {{
  console.error(JSON.stringify({{ missing, cjk }}));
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


def test_browser_english_shell_overview_and_live_switch(tmp_path):
    """Real headless Chromium test: pre-built HTML served with `NM_LANG='en'` renders English UI chrome
    (while keeping Chinese user note content untouched!) and live-switches between `en` and `zh`."""
    import sys
    from pathlib import Path
    from notemanager import builder

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _run_browser

    proj = tmp_path / "bilingual-proj"
    (proj / "sub").mkdir(parents=True)
    (proj / "index.md").write_text("# 项目主页中文标题\n\n用户自己的中文首页正文。\n\n[笔记](note.md)\n", encoding="utf-8")
    (proj / "sub" / "child.md").write_text("# 子目录笔记\n\n子目录正文。\n", encoding="utf-8")
    (proj / "note.md").write_text(
        "# 中文笔记标题\n\n用户正文保留中文。\n\n> 引用段落内容\n\n```\nplain code\n```\n",
        encoding="utf-8",
    )
    builder.full_build(proj)
    ui = proj / ".NoteManager" / "html"

    # 1. Verify note page in English + live switch to Chinese
    note_page = ui / "note.html"
    note_page.write_text(
        web._inject_html_lang_and_boot(note_page.read_text(encoding="utf-8"), lang="en"),
        encoding="utf-8",
    )
    script_note = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    out.htmlLang = document.documentElement.getAttribute('lang');
    out.tabsEn = Array.from(document.querySelectorAll('.nm-tab')).map(function (b) { return b.textContent.trim(); });
    out.consoleEn = document.querySelector('.nm-sidebar-crumbs a[href="/"]').textContent.trim();
    out.pageIdEn = document.getElementById('nm-page-id').textContent.trim();
    out.srcBadgeEn = document.getElementById('nm-source-file-badge').textContent.trim();
    out.codeLangEn = document.querySelector('.nm-codeblock-lang').textContent.trim();
    out.codeCopyEn = document.querySelector('.nm-codeblock-copy').textContent.trim();
    out.quoteLabelEn = document.querySelector('.nm-quoteblock-label').textContent.trim();
    out.noteBody = document.querySelector('#nm-panel-render p').textContent.trim();
    window.NmI18n.setLanguage('zh');
    out.tabsZh = Array.from(document.querySelectorAll('.nm-tab')).map(function (b) { return b.textContent.trim(); });
    out.codeLangZh = document.querySelector('.nm-codeblock-lang').textContent.trim();
    out.quoteLabelZh = document.querySelector('.nm-quoteblock-label').textContent.trim();
    out.pageIdZh = document.getElementById('nm-page-id').textContent.trim();
  } catch (e) { out.error = String(e); }
  document.title = JSON.stringify(out);
}, 1200); });
</script>"""
    r_note = _run_browser(note_page, script_note, url_path="/p/0/", budget_ms=10000)
    assert "error" not in r_note, r_note
    assert r_note["htmlLang"] == "en"
    assert r_note["tabsEn"] == ["Render", "Source", "Diagnostics"]
    assert r_note["consoleEn"] == "Console"
    assert r_note["pageIdEn"].startswith("Window: ")
    assert r_note["srcBadgeEn"].startswith("Src: ")
    assert r_note["codeLangEn"] == "Code"
    assert r_note["codeCopyEn"] == "Copy"
    assert r_note["quoteLabelEn"] == "Quote"
    # User's Chinese note content MUST stay untouched!
    assert "用户正文保留中文" in r_note["noteBody"]
    # Live switch back to zh works without rebuilding!
    assert r_note["tabsZh"] == ["渲染", "源文件", "诊断"]
    assert r_note["codeLangZh"] == "代码"
    assert r_note["quoteLabelZh"] == "引用"
    assert r_note["pageIdZh"].startswith("页面: ")

    # 2. Verify landing overview page in English
    landing_page = ui / "index.html"
    landing_page.write_text(
        web._inject_html_lang_and_boot(landing_page.read_text(encoding="utf-8"), lang="en"),
        encoding="utf-8",
    )
    script_home = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    out.dirHeading = document.querySelector('.nm-dir-overview .nm-overview-heading').textContent.trim();
    out.backBtn = document.getElementById('nm-dir-back').textContent.trim();
    out.panelStats = document.querySelector('.nm-dir-summary-stats').textContent.trim();
    out.readAsNote = document.querySelector('.nm-dir-index-read').textContent.trim();
    out.projectStats = document.querySelector('.nm-overview-stats').textContent.trim();
  } catch (e) { out.error = String(e); }
  document.title = JSON.stringify(out);
}, 1000); });
</script>"""
    r_home = _run_browser(landing_page, script_home, url_path="/p/0/", budget_ms=10000)
    assert "error" not in r_home, r_home
    assert r_home["dirHeading"] == "Directory Overview"
    assert r_home["backBtn"] == "← Back"
    assert "docs" in r_home["panelStats"] and "subdirs" in r_home["panelStats"]
    assert r_home["readAsNote"] == "Open as Note →"
    assert "internal links" in r_home["projectStats"]


def test_export_mobile_html_zip_english_chrome_preserves_chinese_note_content(tmp_path):
    """Offline `.html.zip` exported with `lang='en'` uses English UI chrome & progress messages
    while preserving Chinese user note titles and bodies."""
    import zipfile
    from notemanager.export_bundle import export_mobile_html_zip_bytes

    proj = tmp_path / "exp-notes"
    proj.mkdir()
    (proj / "note.md").write_text("# 中文导出标题\n\n中文导出正文段落。\n", encoding="utf-8")

    progress_msgs: list[str] = []
    zip_bytes, filename = export_mobile_html_zip_bytes(
        proj,
        progress=progress_msgs.append,
        lang="en",
    )
    assert filename == "exp-notes.html.zip"
    assert progress_msgs
    for msg in progress_msgs:
        assert not _CJK_RE.search(msg), f"Unexpected CJK in English export progress: {msg}"

    with zipfile.ZipFile(BytesIO(zip_bytes)) as zf:
        index_html = zf.read("index.html").decode("utf-8")
        note_html = zf.read("note.html").decode("utf-8")

    assert '<html lang="en">' in index_html
    assert '<html lang="en">' in note_html
    assert "中文导出标题" in index_html
    assert "中文导出标题" in note_html
    assert "中文导出正文段落" in note_html

    # Strip user note title/body and check that exported UI chrome has zero CJK
    index_chrome = _visible_text(index_html).replace("中文导出标题", "")
    note_chrome = (
        _visible_text(note_html)
        .replace("中文导出标题", "")
        .replace("中文导出正文段落。", "")
        .replace("中文导出正文段落", "")
    )
    assert not _CJK_RE.search(index_chrome), f"Unexpected CJK in export index chrome: {index_chrome}"
    assert not _CJK_RE.search(note_chrome), f"Unexpected CJK in export note chrome: {note_chrome}"


def test_browser_english_interactive_modules(tmp_path):
    """Real headless Chromium test: shortcuts modal, image action buttons & edit-choice dialog,
    and command-line feedback render in English when `NM_LANG='en'`."""
    import base64
    import sys
    from pathlib import Path
    from notemanager import builder

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _run_browser

    png_1x1 = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    )
    proj = tmp_path / "interactive-en"
    proj.mkdir()
    (proj / "pic.png").write_bytes(png_1x1)
    (proj / "note.md").write_text(
        "# 交互测试笔记\n\n![示意图](pic.png)\n\n用户中文内容。\n",
        encoding="utf-8",
    )
    builder.full_build(proj)
    ui = proj / ".NoteManager" / "html"
    note_page = ui / "note.html"
    note_page.write_text(
        web._inject_html_lang_and_boot(note_page.read_text(encoding="utf-8"), lang="en"),
        encoding="utf-8",
    )

    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    out.imgBtns = Array.from(document.querySelectorAll('.nm-annotated-media .nm-image-actions button'))
      .filter(function (b) { return b.style.display !== 'none'; })
      .map(function (b) { return b.textContent.trim(); });
    var editBtn = document.querySelector('.nm-image-edit-btn');
    if (editBtn) editBtn.click();
    var choiceDlg = document.querySelector('.nm-edit-choice-dialog');
    out.choiceTitle = choiceDlg ? choiceDlg.querySelector('h2').textContent.trim() : '';
    out.choiceBtns = choiceDlg
      ? Array.from(choiceDlg.querySelectorAll('.nm-export-actions button')).map(function (b) { return b.textContent.trim(); })
      : [];
    if (choiceDlg) {
      var annBtn = choiceDlg.querySelector('.nm-edit-annotate');
      if (annBtn) annBtn.click();
    }
    var editorDlg = document.querySelector('.nm-annotate-dialog');
    out.annTitle = editorDlg ? editorDlg.querySelector('h2').textContent.trim() : '';
    out.annEditBtns = editorDlg
      ? Array.from(editorDlg.querySelectorAll('.nm-diagram-edit-toolbar button.nm-annotate-action'))
          .map(function (b) { return b.textContent.trim(); })
          .filter(Boolean)
      : [];
    if (editorDlg) editorDlg.querySelector('.nm-annotate-close').click();

    if (window.NmEx && typeof window.NmEx.run === 'function') {
      out.exReject = window.NmEx.run(window.NmEx.currentView(), 'w');
    }

    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'k', ctrlKey: true, bubbles: true }));
    var cmdDlg = document.querySelector('.nm-cmd-overlay');
    out.cmdPlaceholder = cmdDlg ? (cmdDlg.querySelector('input') || {}).placeholder || '' : '';
    out.cmdText = cmdDlg ? cmdDlg.textContent : '';
  } catch (e) { out.error = String(e); }
  document.title = JSON.stringify(out);
}, 1200); });
</script>"""
    res = _run_browser(note_page, script, url_path="/p/0/", budget_ms=10000)
    assert "error" not in res, res
    assert res["imgBtns"] == ["Annotate", "Zoom", "Edit", "Delete"]
    assert res["choiceTitle"] == "Edit Image"
    assert res["choiceBtns"] == ["Annotate Image", "External Editor"]
    assert res["annTitle"] == "Image Annotation"
    assert res["annEditBtns"][:5] == ["Undo", "Redo", "Copy", "Cut", "Paste"]
    assert res["exReject"] and res["exReject"].get("error") is True
    assert res["exReject"].get("message")
    assert not _CJK_RE.search(res["exReject"]["message"]), res["exReject"]
    assert not _CJK_RE.search(res["cmdPlaceholder"]), res["cmdPlaceholder"]
    assert not _CJK_RE.search(res["cmdText"]), res["cmdText"]


