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
