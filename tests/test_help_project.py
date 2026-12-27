from pathlib import Path

import notemanager.help as help_mod


def test_builtin_help_project_builds_read_only_pages(tmp_path, monkeypatch):
    monkeypatch.setattr(help_mod, "HOME_NM_DIR", tmp_path)
    monkeypatch.setattr(help_mod, "_BUILT", None)
    html_dir = help_mod.ensure_help_html()
    assert (html_dir / "index.html").is_file()
    assert (html_dir / "editor.html").is_file()
    assert (html_dir / "objects.html").is_file()
    assert (html_dir / "workspace.html").is_file()
    index = (html_dir / "index.html").read_text(encoding="utf-8")
    assert "NoteManager WebUI" in index   # 首页标题（index.rst）
    assert "<title>NoteManager WebUI</title>" in index
    # 扁平帮助工程没有子目录图，但根 index.rst 的正文必须出现在主页上。
    assert "快速开始" in index and "操作原理" in index
    assert index.index("快速开始") < index.index("nm-reading-home")
    # 入口摘要不能重复成小号“1. 文档标题”；根目录名也不能是内部目录 source。
    assert "1. NoteManager WebUI" not in index
    assert '<h3 class="nm-dir-summary-title">NoteManager WebUI</h3>' in index
    assert '"editable": false' in index
    assert "nm-help.js" in index
    assert 'href="editor.html"' in index
    assert "nm-source-statusbar" in index
    assert (html_dir / "_static" / "nm-help.js").is_file()
    workspace = (html_dir / "workspace.html").read_text(encoding="utf-8")
    assert "正则表达式速查" in workspace and "fn:" in workspace
    # 版本历史：仓库根 HISTORY.md 随帮助一起建，首页有入口
    hist = html_dir / "版本历史.html"
    assert hist.is_file() and "未发布" in hist.read_text(encoding="utf-8")
    assert 'href="版本历史.html"' in index and "版本历史" in index
    assert (help_mod.help_source_dir() / "版本历史.md").read_text(encoding="utf-8").startswith("# 版本历史")


def test_help_route_serves_builtin_index(tmp_path, monkeypatch):
    import urllib.request

    monkeypatch.setattr(help_mod, "HOME_NM_DIR", tmp_path)
    monkeypatch.setattr(help_mod, "_BUILT", None)
    html_dir = help_mod.ensure_help_html()

    class FakeDaemon:
        def get_help_html_dir(self):
            return html_dir

    from notemanager.web import start_web_server
    server = start_web_server(FakeDaemon(), 0)
    try:
        port = server.server_address[1]
        body = urllib.request.urlopen(
            f"http://127.0.0.1:{port}/help/", timeout=5
        ).read().decode("utf-8")
        assert "NoteManager WebUI" in body
    finally:
        server.shutdown()
        server.server_close()


def test_help_entry_points_on_console_home_and_note_pages():
    """帮助入口：控制台头部链接 + 三步引导；项目主页新手引导条；所有笔记/目录页右上角 ?。
    以前这些地方都没有入口，新手第一次进来不知道从哪开始。"""
    from notemanager.web import _render_panel
    from notemanager.builder import full_build
    import test_browser_editor_smoke as S
    import tempfile
    import threading

    class FakeDaemon:
        _lock = threading.Lock()
        _observers: dict = {}
        config: dict = {}

        def get_help_html_dir(self):
            return Path("/nonexistent")

    html = _render_panel(FakeDaemon())
    assert 'href="/help/index.html"' in html and 'onclick="return nmOpenHelp(\'\')"' in html
    assert "第一次使用？三步开始" in html and "nmOpenHelp" in html
    ui = S._make_project(Path(tempfile.mkdtemp()), "# T\n\n正文\n")
    full_build(ui.parent.parent)
    home = (ui / "index.html").read_text(encoding="utf-8")
    note = (ui / "a.html").read_text(encoding="utf-8")
    for page in (home, note):
        assert 'id="nm-open-help"' in page and "function nmOpenHelp" in page, page[:200]
    from notemanager import overview as overview_mod
    landing = overview_mod.render_landing_overview({"project": "P", "stats": {"documents": 1}})
    assert "nm-getting-started" in landing and "快捷键" in landing and "nmOpenHelp('搜索')" in landing


def test_getting_started_bar_shows_once_per_rebuild(tmp_path, monkeypatch):
    """“第一次来？”引导条：整体重建写 build_id，主页按 data-nm-build 记在 localStorage，只在
    该次重建后首次访问显示；增量更新笔记不换 build_id（不会每次保存后又冒出来）。"""
    import test_browser_editor_smoke as S
    from notemanager.builder import full_build, update_file
    ui = S._make_project(tmp_path, "# T\n\n正文\n")
    root = ui.parent.parent
    full_build(root)
    bid = (root / ".NoteManager" / "build_id").read_text(encoding="utf-8").strip()
    assert bid.isdigit()
    home = (ui / "index.html").read_text(encoding="utf-8")
    assert f'class="nm-getting-started" data-nm-build="{bid}"' in home
    assert "nm-gs-seen:" in home and 'class="nm-gs-close"' in home
    update_file(root, root / "a.md")
    assert (root / ".NoteManager" / "build_id").read_text(encoding="utf-8").strip() == bid


def test_help_source_editor_advertises_readonly_capability(tmp_path, monkeypatch):
    """只读帮助页也认识编辑器命令，只是说明当前缺少可写能力，而不是“未知命令”。"""
    from test_browser_editor_smoke import _run_browser

    monkeypatch.setattr(help_mod, "HOME_NM_DIR", tmp_path)
    monkeypatch.setattr(help_mod, "_BUILT", None)
    html_dir = help_mod.ensure_help_html()
    result = _run_browser(
        html_dir / "editor.html",
        """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var caps = window.NmSourceView.capabilities();
    out.readOnly = caps.readOnly;
    out.editable = caps.editable;
    var r = window.NmEx.run('source', 'w');
    out.message = r && r.message;
    out.cmdError = r && r.error;
    document.title = JSON.stringify(out);
  } catch (e) { document.title = JSON.stringify({error: String(e)}); }
}, 800); });
</script>""",
        url_path="/help/",
    )
    assert result.get("error") is None, result
    assert result["readOnly"] is True and result["editable"] is False, result
    assert result["cmdError"] is True, result
    assert "只读" in result["message"] and "未知" not in result["message"], result


def test_help_project_copies_static_images(tmp_path, monkeypatch):
    monkeypatch.setattr(help_mod, "HOME_NM_DIR", tmp_path)
    monkeypatch.setattr(help_mod, "_BUILT", None)
    html_dir = help_mod.ensure_help_html()
    src_assets = help_mod._PACKAGE_HELP / "_static"
    if not src_assets.is_dir():
        return
    copied = [p for p in src_assets.glob("*") if p.is_file() and (html_dir / "_static" / p.name).is_file()]
    assert copied, "帮助工程应把 _static 里的图片一并复制"


def test_help_page_shows_existing_annotation_overlay(tmp_path, monkeypatch):
    """只读帮助页也必须显示 _static 图片旁的 .ann.svg 标注层，只是不能编辑。"""
    from test_browser_editor_smoke import _run_browser

    monkeypatch.setattr(help_mod, "HOME_NM_DIR", tmp_path)
    monkeypatch.setattr(help_mod, "_BUILT", None)
    html_dir = help_mod.ensure_help_html()
    result = _run_browser(
        html_dir / "index.html",
        """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var layer = document.querySelector('.nm-annotation-layer');
  var img = document.querySelector('img[src*="nm-paste-index"]');
  document.title = JSON.stringify({
    layer: !!layer,
    children: layer ? layer.childElementCount : 0,
    image: !!img,
    editDisabled: !document.querySelector('.nm-image-edit-btn') ||
      getComputedStyle(document.querySelector('.nm-image-edit-btn')).display === 'none'
  });
}, 1800); });
</script>""",
        url_path="/help/",
        budget_ms=9000,
    )
    assert result["layer"] is True, result
    assert result["children"] > 0, result
    assert result["image"] is True, result


def test_builtin_english_help_project_builds_zero_cjk_and_valid_refs(tmp_path, monkeypatch):
    import json
    import re

    monkeypatch.setattr(help_mod, "HOME_NM_DIR", tmp_path)
    monkeypatch.setattr(help_mod, "_BUILT", None)
    html_dir = help_mod.ensure_help_html(lang="en")
    expected_pages = (
        "index.html",
        "editor.html",
        "hotkey_cmd.html",
        "navigation.html",
        "nmrignore.html",
        "note_format.html",
        "objects.html",
        "ref.html",
        "setting.html",
        "workspace.html",
        "history.html",
    )
    for name in expected_pages:
        assert (html_dir / name).is_file(), f"Missing English help page: {name}"

    index_html = (html_dir / "index.html").read_text(encoding="utf-8")
    assert "Quick Start" in index_html and "How It Works" in index_html
    assert 'href="history.html"' in index_html

    # Verify zero CJK in all 10 English .rst source files and their rendered content
    cjk_re = re.compile(r"[\u4e00-\u9fff]")
    for src in sorted((help_mod._PACKAGE_HELP / "en").glob("*.rst")):
        assert not cjk_re.search(src.read_text(encoding="utf-8")), f"CJK in {src.name}"

    for name in expected_pages:
        if name == "history.html":
            hist_html = (html_dir / name).read_text(encoding="utf-8")
            assert "Version History" in hist_html
            assert "maintained in Chinese" in hist_html
            continue
        raw = (html_dir / name).read_text(encoding="utf-8")
        if name == "index.html":
            m = re.search(r'<div class="nm-dir-index-body">(.*?)<section id="nm-reading-home"', raw, re.S)
        else:
            m = re.search(r'<div id="nm-panel-render"[^>]*>(.*?)(?:<div id="nm-related"|</article>)', raw, re.S)
        assert m is not None, f"Could not extract rendered body from {name}"
        # Strip code-frame/quote-frame data-i18n static fallback labels (translated at runtime by nm-i18n.js)
        body_no_chrome = re.sub(r'data-i18n="[^"]*"[^>]*>[^<]*<', '><', m.group(1))
        assert not cjk_re.search(body_no_chrome), f"Unexpected CJK in English help body {name}"

    # Verify zero error/warn build diagnostics on the 10 English .rst files
    review_dir = html_dir / "_index" / "reviews"
    if review_dir.is_dir():
        for rf in review_dir.glob("*.json"):
            if "history" in rf.name:
                continue
            data = json.loads(rf.read_text(encoding="utf-8"))
            bad = [r for r in (data.get("records") or []) if r.get("level") in ("error", "warn")]
            assert not bad, f"Build warnings/errors in English help {rf.name}: {bad}"


def test_help_route_switches_between_zh_and_en_and_maps_history(tmp_path, monkeypatch):
    import urllib.request

    monkeypatch.setattr(help_mod, "HOME_NM_DIR", tmp_path)
    monkeypatch.setattr(help_mod, "_BUILT", None)

    class FakeBilingualDaemon:
        lang = "zh"

        def current_language(self, accept_language=None):
            return self.lang

        def configured_language(self):
            return self.lang

        def get_help_html_dir(self, lang=None):
            return help_mod.ensure_help_html(lang=lang or self.lang)

    daemon = FakeBilingualDaemon()
    from notemanager import web as web_mod
    from notemanager.web import start_web_server

    prev_daemon_ref = web_mod.WebHandler.daemon_ref
    server = start_web_server(daemon, 0)
    try:
        port = server.server_address[1]
        zh_index = urllib.request.urlopen(f"http://127.0.0.1:{port}/help/", timeout=10).read().decode("utf-8")
        assert "快速开始" in zh_index

        daemon.lang = "en"
        en_index = urllib.request.urlopen(f"http://127.0.0.1:{port}/help/", timeout=10).read().decode("utf-8")
        assert "Quick Start" in en_index
        assert "快速开始" not in en_index

        # Requesting /help/版本历史.html under English falls back cleanly to history.html
        hist_url = f"http://127.0.0.1:{port}/help/" + urllib.parse.quote("版本历史.html")
        en_hist = urllib.request.urlopen(hist_url, timeout=10).read().decode("utf-8")
        assert "Version History" in en_hist
    finally:
        server.shutdown()
        server.server_close()
        web_mod.WebHandler.daemon_ref = prev_daemon_ref


def test_english_help_browser_dom_zero_visible_cjk_and_command_anchors(tmp_path, monkeypatch):
    import re
    from test_browser_editor_smoke import _run_browser

    monkeypatch.setattr(help_mod, "HOME_NM_DIR", tmp_path)
    monkeypatch.setattr(help_mod, "_BUILT", None)
    html_dir = help_mod.ensure_help_html(lang="en")
    page = html_dir / "hotkey_cmd.html"
    raw = page.read_text(encoding="utf-8").replace(
        "<head>",
        '<head><script>window.NM_LANG="en";window.NM_CONFIGURED_LANG="en";</script>',
        1,
    )
    page.write_text(raw, encoding="utf-8")

    result = _run_browser(
        page,
        """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    out.htmlLang = document.documentElement.getAttribute('lang');
    out.helpBar = (document.querySelector('.nm-help-back-bar') || {}).innerText || '';
    out.nmrCmdAnchor = !!document.getElementById('nmr-cmd');
    out.aliasAnchor = !!document.getElementById('cmd-alias');
    out.namespaceAnchor = !!document.getElementById('cmd-namespace');
    out.cmdHelpNmr = window.nmCommandHelp && window.nmCommandHelp.path(':nmr add');
    out.cmdHelpAlias = window.nmCommandHelp && window.nmCommandHelp.path(':alias');
    out.readonlyWrite = window.NmEx && window.NmEx.run('source', 'w');
    // Visible text excluding hidden history link if any
    out.visibleText = document.body.innerText || '';
    document.title = JSON.stringify(out);
  } catch (e) { document.title = JSON.stringify({error: String(e)}); }
}, 900); });
</script>""",
        url_path="/help/",
    )
    assert result.get("error") is None, result
    assert result["htmlLang"] == "en"
    assert "Built-in Help · Read-only · Press q to close" in result["helpBar"]
    assert result["nmrCmdAnchor"] is True
    assert result["aliasAnchor"] is True
    assert result["namespaceAnchor"] is True
    assert result["cmdHelpNmr"]["path"] == "hotkey_cmd.html#nmr-cmd"
    assert result["cmdHelpAlias"]["path"] == "hotkey_cmd.html#cmd-alias"
    assert "read-only" in (result["readonlyWrite"]["message"] or "").lower()
    assert not re.search(r"[\u4e00-\u9fff]", result["visibleText"]), result["visibleText"][:500]
