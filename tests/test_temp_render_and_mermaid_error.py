import json
import time
from pathlib import Path

from notemanager.daemon import NoteManagerDaemon
from notemanager.renderer.template import wrap_html


def test_wrap_html_includes_mermaid_error_handler() -> None:
    html = wrap_html(
        '<pre class="mermaid">graph TD\nA-->B</pre>',
        'Demo',
        'demo.html',
    )
    assert 'nmMermaidError' in html
    assert 'mermaid.run' in html


def test_wrap_html_does_not_use_first_mermaid_fallback_for_parse_error() -> None:
    html = wrap_html(
        '<pre class="mermaid">graph TD\nA-->B</pre>',
        'Demo',
        'demo.html',
    )
    assert 'data-nm-mermaid-root' in html
    assert 'if(!node) node = document.querySelector(\'pre.mermaid[data-nm-mermaid-root="true"]\')' not in html


def test_temp_view_refreshes_when_source_file_changes(tmp_path: Path) -> None:
    source = tmp_path / 'demo.md'
    source.write_text('# Demo\n\nhello\n', encoding='utf-8')

    daemon = NoteManagerDaemon()
    daemon.get_temp_view_dir = lambda: tmp_path / 'temp_views'
    daemon._render_temp_view(source)
    first_name = (daemon.get_temp_view_dir() / (daemon._temp_key_for_source(source) + '.html')).read_text(encoding='utf-8')

    source.write_text('# Demo\n\nupdated\n', encoding='utf-8')
    time.sleep(0.02)
    daemon._render_temp_view(source)

    second_name = (daemon.get_temp_view_dir() / (daemon._temp_key_for_source(source) + '.html')).read_text(encoding='utf-8')
    assert 'updated' in second_name
    assert first_name != second_name

    meta = json.loads((daemon.get_temp_view_dir() / (daemon._temp_key_for_source(source) + '.meta.json')).read_text(encoding='utf-8'))
    assert meta['source_path'] == str(source)
    assert meta['mtime_ns'] == source.stat().st_mtime_ns


def test_temp_view_html_includes_auto_refresh_probe(tmp_path: Path) -> None:
    source = tmp_path / 'probe.md'
    source.write_text('# Demo\n\nhello\n', encoding='utf-8')

    daemon = NoteManagerDaemon()
    daemon.get_temp_view_dir = lambda: tmp_path / 'temp_views'
    html = (daemon.get_temp_view_dir() / (daemon._temp_key_for_source(source) + '.html'))
    daemon._render_temp_view(source)
    content = html.read_text(encoding='utf-8')

    assert '/temp/check' in content
    assert 'setInterval' in content
    assert 'tabindex="0"' in content
    assert 'nm-render-vim.js' in content
    assert 'nm-source-view.js' in content
    assert 'nm-editor.js' in content
    assert 'codemirror/keymap/vim.js' in content
    assert 'nm-source-statusbar' in content
    assert 'nm-source-ro' in content
    assert 'nm-source-count' in content
    assert '"flavor": "temp"' in content
    assert 'nm-temp-banner' in content
    assert '<link rel="icon" type="image/x-icon" href="/favicon.ico?v=2">' in content
    assert 'open_id' in content and '/api/temp_close' in content
    assert '"editable": true' in content


def test_check_reports_unclosed_markdown_math(tmp_path: Path) -> None:
    from notemanager.checker import check_file

    source = tmp_path / 'broken_math.md'
    source.write_text('# Demo\n\n$$\\frac{1}{2}\n', encoding='utf-8')

    diags = check_file(source)
    assert diags
    assert any('LaTeX' in d.message for d in diags)
    assert diags[0].line == 3


def test_check_reports_incomplete_mermaid_block(tmp_path: Path) -> None:
    from notemanager.checker import check_file

    source = tmp_path / 'broken_mermaid.md'
    source.write_text('# Demo\n\n```mermaid\nflowchart TD\nA[foo\n```\n', encoding='utf-8')

    diags = check_file(source)
    assert diags
    assert any('Mermaid' in d.message for d in diags)
    assert diags[0].line == 3


def test_check_does_not_report_parse_error_for_valid_mermaid() -> None:
    from notemanager.checker import check_file

    source = Path('/tmp/nmr_valid_mermaid_check.md')
    source.write_text(
        '# Demo\n\n```mermaid\n' \
        'graph TD\n' \
        '    A[Start] --> B[Next]\n' \
        '    B --> C[Done]\n' \
        '```\n',
        encoding='utf-8',
    )
    try:
        diags = check_file(source)
        assert not any('Parse error' in d.message for d in diags)
    finally:
        source.unlink(missing_ok=True)


def test_check_does_not_report_classdiagram_interface_marker() -> None:
    from notemanager.checker import check_file

    source = Path('/tmp/nmr_classdiagram_interface_marker.md')
    source.write_text(
        '# Demo\n\n```mermaid\n'
        'classDiagram\n'
        '    class ShmBackend {\n'
        '        <<interface>>\n'
        '        +Create(name, size) void*\n'
        '    }\n'
        '    class ShmBackendPosix\n'
        '    ShmBackend <|-- ShmBackendPosix\n'
        '```\n',
        encoding='utf-8',
    )
    try:
        diags = check_file(source)
        assert not diags
    finally:
        source.unlink(missing_ok=True)


def test_mermaid_waits_until_page_visible(tmp_path):
    """Firefox 不排版后台标签页（隐藏时尺寸为 0）：页面隐藏时不渲染 mermaid，回到前台再渲，
    否则布局报 “Could not find a suitable point for the given distance”。"""
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _make_project, _run_browser
    ui = _make_project(tmp_path, "```mermaid\nflowchart TD\n  A[开始] --> B[结束]\n```\n", ext=".md")
    script = """<script>
window.__nmHiddenFake = true;
Object.defineProperty(document, 'hidden', {get: function () { return window.__nmHiddenFake; }, configurable: true});
Object.defineProperty(document, 'visibilityState', {get: function () { return window.__nmHiddenFake ? 'hidden' : 'visible'; }, configurable: true});
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var pre = document.querySelector('pre.mermaid');
    out.whileHidden = pre.textContent.indexOf('<') < 0 && !pre.querySelector('svg');
    window.__nmHiddenFake = false;
    document.dispatchEvent(new Event('visibilitychange'));
    setTimeout(function () {
      out.afterVisible = !!pre.querySelector('svg');
      out.noError = !document.querySelector('.nmMermaidError');
      document.title = JSON.stringify(out);
    }, 1500);
  } catch (e) { document.title = JSON.stringify({error: String(e)}); }
}, 1200); });
</script>"""
    r = _run_browser(ui / "a.html", script, budget_ms=10000)
    assert r.get("whileHidden") and r.get("afterVisible") and r.get("noError"), r


def test_inline_scripts_parse_in_strict_engine(tmp_path):
    """模板里的内联脚本必须能被严格解析器接受：曾在 f-string 里写成真实换行（Firefox 直接
    SyntaxError，整段 mermaid 处理脚本不执行）。用 node --check 逐段检查。"""
    import re, shutil, subprocess, sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _make_project
    node = shutil.which("node")
    if node is None:
        import pytest
        pytest.skip("node 不在 PATH")
    ui = _make_project(tmp_path, "# T\n\n```mermaid\nflowchart TD\n  A --> B\n```\n", ext=".md")
    html = (ui / "a.html").read_text(encoding="utf-8")
    blocks = re.findall(r'<script(?![^>]*type="application/json")[^>]*>(.*?)</script>', html, re.S)
    assert blocks
    for i, b in enumerate(blocks):
        if not b.strip():
            continue
        f = tmp_path / f"s{i}.js"
        f.write_text(b, encoding="utf-8")
        r = subprocess.run([node, "--check", str(f)], capture_output=True, text=True)
        assert r.returncode == 0, f"内联脚本 {i} 语法错误:\n{r.stderr[:800]}"


def test_temp_page_is_editable_and_save_updates_source(tmp_path):
    source = tmp_path / "editable.md"
    source.write_text("# Demo\n\nhello\n", encoding="utf-8")
    daemon = NoteManagerDaemon()
    daemon.get_temp_view_dir = lambda: tmp_path / "temp_views"

    url = daemon._render_temp_view(source)
    key = url.rsplit("/", 1)[-1][:-len(".html")]
    page = daemon.get_temp_view_dir() / f"{key}.html"
    content = page.read_text(encoding="utf-8")
    assert 'body class="nm-temp-page"' in content
    assert 'nm-temp-banner' in content
    assert 'open_id' in content and '/api/temp_close' in content
    assert '"editable": true' in content

    saved = daemon.save_temp_source(key, "# Demo\n\nupdated\n")
    assert saved["ok"] is True and saved["temp"] is True, saved
    assert source.read_text(encoding="utf-8") == "# Demo\n\nupdated\n"
    assert "updated" in page.read_text(encoding="utf-8")

    items = daemon.list_temp_views()
    assert items and items[0]["key"] == key
    assert items[0]["source_path"] == str(source)


def test_temp_source_save_rejects_unknown_key(tmp_path):
    source = tmp_path / "note.md"
    source.write_text("# Demo\n", encoding="utf-8")
    daemon = NoteManagerDaemon()
    daemon.get_temp_view_dir = lambda: tmp_path / "temp_views"
    daemon._render_temp_view(source)

    result = daemon.save_temp_source("not-a-key", "# Demo\n\nnope\n")
    assert result["ok"] is False
    assert "临时页面" in result["error"]


def test_clean_temp_views_modes_and_open_guard(tmp_path):
    a = tmp_path / "keep.md"
    b = tmp_path / "drop.md"
    c = tmp_path / "gone.md"
    for path in (a, b, c):
        path.write_text(f"# {path.stem}\n\nbody\n", encoding="utf-8")
    daemon = NoteManagerDaemon()
    daemon.get_temp_view_dir = lambda: tmp_path / "temp_views"
    ka = daemon._render_temp_view(a).rsplit("/", 1)[-1][:-len(".html")]
    kb = daemon._render_temp_view(b).rsplit("/", 1)[-1][:-len(".html")]
    kc = daemon._render_temp_view(c).rsplit("/", 1)[-1][:-len(".html")]
    c.unlink()
    daemon.mark_temp_open(ka, "open-tab")

    # 失效记录清理；全部模式跳过打开页。
    result = daemon.clean_temp_views("missing")
    assert result["ok"] is True and kc in result["deleted"], result
    assert result["skipped_open"] == [], result
    assert next(x for x in daemon.list_temp_views(limit=None) if x["key"] == ka)["open"] is True

    result = daemon.clean_temp_views("pattern", pattern="*drop*")
    assert result["ok"] is True and kb in result["deleted"], result
    assert a.is_file() and b.is_file()  # 清理记录绝不删除源文件

    result = daemon.clean_temp_views("all")
    assert result["ok"] is True and not result["deleted"], result
    assert result["skipped_open"] == [ka], result
    assert ka in {item["key"] for item in daemon.list_temp_views(limit=None)}

    result = daemon.clean_temp_views("key", key=ka)
    assert result["ok"] is False and result.get("skipped_open") is True, result
    daemon.mark_temp_closed(ka, "open-tab")
    result = daemon.clean_temp_views("key", key=ka)
    assert result["ok"] is True and result["deleted"] == [ka], result
