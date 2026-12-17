"""笔记里的搜索链接 nmr:grep:<正则> / nmr:search:<查询>（docs/搜索策略说明.md）：
点击 = 填入搜索框并执行，结果在侧栏。"""
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_browser_editor_smoke import _make_project, _run_browser  # noqa: E402


def test_search_links_run_sidebar_search(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (root / "a.md").write_text(
        "# 甲\n\n- [grep](nmr:grep:RkValue+)\n- [搜索](nmr:search:乙文档)\n", encoding="utf-8")
    (root / "b.md").write_text("# 乙文档\n\n斑马兽 RkValue 类。\n", encoding="utf-8")
    from notemanager.builder import full_build
    full_build(root)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  function results() { var el = document.querySelector('#nm-search-results, .nm-search-results, [class*=nm-sidebar-results], [id*=nm-sidebar-results]'); return el ? el.textContent : document.body.textContent; }
  try {
    var links = document.querySelectorAll('#nm-panel-render a[href^="nmr:"]');
    out.count = links.length; out.title = links[0].title;
    links[0].click();
    setTimeout(function () {
      try {
        out.grepValue = document.getElementById('nm-search').value;
        var sr = document.getElementById('nm-sidebar-search-results');
        out.grepShown = sr && sr.style.display !== 'none' && sr.textContent.indexOf('乙文档') >= 0 && location.href.indexOf('a.html') >= 0;
        links[1].click();
        setTimeout(function () {
          try {
            out.searchValue = document.getElementById('nm-search').value;
            var sr2 = document.getElementById('nm-sidebar-search-results');
            out.searchShown = !!(sr2 && sr2.textContent.indexOf('乙文档') >= 0 && sr2.style.display !== 'none');
            out.view = (document.getElementById('nm-sidebar-view-results') || {}).className; out.sr2 = sr2 ? sr2.textContent.slice(0, 40) : null;
            document.title = JSON.stringify(out);
          } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
        }, 900);
      } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
    }, 1500);
  } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
}, 800); });
</script>"""
    r = _run_browser(page, script, budget_ms=12000)
    assert "error" not in r, r
    assert r["count"] == 2 and "工程内搜索" in r["title"], r
    assert r["grepValue"] == "grep:RkValue+" and r["grepShown"], r      # 全局扫描，结果在侧栏，页面不跳走
    assert r["searchValue"] == "乙文档" and r["searchShown"], r          # 索引搜索（标题等映射字段）命中


def test_ref_with_search_syntax_gets_hint(tmp_path):
    """:ref:`grep <grep:gq>` 把搜索语法当标签：诊断要给出正确写法（去掉 :ref:，直接写成链接）。

    搜索链接现在只有两种写法：构建期解析的 `` `文字 <grep:正则>`_ ``（以及 dtag:/index:/
    chapter:/fname:）和运行时在侧栏执行搜索的 `` `文字 <nmr:grep:…>`_ ``。拿 :ref: 包住它们
    都会失败，提示要分别说清楚。
    """
    from notemanager.builder import full_build
    root = tmp_path / "project"
    root.mkdir()
    (root / "a.rst").write_text("标题\n====\n\n:ref:`grep <grep:gq>` 这是一个链接。\n", encoding="utf-8")
    full_build(root)
    diag = (root / ".NoteManager" / "html" / "_diag" / "a.txt").read_text(encoding="utf-8")
    assert "没有命中（gq）" in diag, diag
    assert ":ref:` 只解析标签/标题/索引词" in diag, diag
    assert "`文字 <grep:gq>`_" in diag, diag

    (root / "a.rst").write_text(
        "标题\n====\n\n:ref:`数学 <nmr:search:数学>`\n\n:ref:`标题 <dtag:Linux>`\n", encoding="utf-8"
    )
    full_build(root)
    diag = (root / ".NoteManager" / "html" / "_diag" / "a.txt").read_text(encoding="utf-8")
    assert "nmr:search:数学" in diag and "`:ref:` 不能用来写搜索链接" in diag, diag
    assert "nmr:nmr:" not in diag, diag


def test_dgrep_search_type_scopes_to_current_directory(tmp_path):
    from notemanager.builder import full_build
    from test_browser_editor_smoke import _make_project, _run_browser

    root = tmp_path / "project"
    root.mkdir()
    (root / "root.md").write_text("# Root\n\n正文 root\n", encoding="utf-8")
    (root / "sub").mkdir()
    (root / "sub" / "note.md").write_text("# Sub\n\n正文 sub\n", encoding="utf-8")
    full_build(root)
    page = root / ".NoteManager" / "html" / "index.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var input = document.getElementById('nm-search');
    input.value = 'dgrep:正文';
    input.dispatchEvent(new Event('input', {bubbles: true}));
    setTimeout(function () {
      var sr = document.getElementById('nm-sidebar-search-results');
      out.shown = !!(sr && sr.style.display !== 'none');
      out.html = sr ? sr.innerHTML : '';
      out.text = sr ? sr.textContent : '';
      document.title = JSON.stringify(out);
    }, 1500);
  } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
}, 800); });
</script>"""
    r = _run_browser(page, script, suffix="#nm-dir=sub", budget_ms=8000)
    assert r.get("error") is None, r
    assert r["shown"] is True, r
    assert "sub/note.html" in r["html"], r
    assert "root.html" not in r["html"], r


def test_dgrep_in_command_palette_uses_shared_search(tmp_path):
    from notemanager.builder import full_build
    from test_browser_editor_smoke import _run_browser

    root = tmp_path / "project"
    root.mkdir()
    (root / "root.md").write_text("# Root\n\n正文 root\n", encoding="utf-8")
    (root / "sub").mkdir()
    (root / "sub" / "note.md").write_text("# Sub\n\n正文 sub\n", encoding="utf-8")
    full_build(root)
    page = root / ".NoteManager" / "html" / "index.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    window.nmOpenCommandPalette();
    var input = document.getElementById('nm-cmd-input');
    input.value = 'dgrep:正文';
    input.dispatchEvent(new Event('input', {bubbles: true}));
    setTimeout(function () {
      out.rows = Array.prototype.map.call(document.querySelectorAll('.nm-cmd-item'), function (n) {
        return n.textContent;
      });
      document.title = JSON.stringify(out);
    }, 1500);
  } catch (e) { document.title = JSON.stringify({error: String(e)}); }
}, 800); });
</script>"""
    r = _run_browser(page, script, suffix="#nm-dir=sub", budget_ms=8000)
    assert r.get("error") is None, r
    assert any("sub/note.html" in row for row in r["rows"]), r
    assert not any("root.html" in row for row in r["rows"]), r


def test_fn_search_finds_directories_in_sidebar_and_command_palette(tmp_path):
    from notemanager.builder import full_build
    from test_browser_editor_smoke import _run_browser

    root = tmp_path / "project"
    root.mkdir()
    (root / "root.md").write_text("# Root\n\nbody\n", encoding="utf-8")
    (root / "sub").mkdir()
    (root / "sub" / "note.md").write_text("# Sub\n\nbody\n", encoding="utf-8")
    full_build(root)
    page = root / ".NoteManager" / "html" / "index.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var input = document.getElementById('nm-search');
    input.value = 'fn:sub';
    input.dispatchEvent(new Event('input', {bubbles: true}));
    setTimeout(function () {
      var sr = document.getElementById('nm-sidebar-search-results');
      out.sidebar = sr ? sr.innerHTML : '';
      window.nmOpenCommandPalette();
      var cmd = document.getElementById('nm-cmd-input');
      cmd.value = 'fn:sub';
      cmd.dispatchEvent(new Event('input', {bubbles: true}));
      setTimeout(function () {
        out.palette = Array.prototype.map.call(document.querySelectorAll('.nm-cmd-item'), function (n) {
          return n.textContent;
        });
        document.title = JSON.stringify(out);
      }, 1500);
    }, 1500);
  } catch (e) { document.title = JSON.stringify({error: String(e)}); }
}, 800); });
</script>"""
    r = _run_browser(page, script, budget_ms=10000)
    assert r.get("error") is None, r
    assert "index.html#nm-dir=sub" in r["sidebar"], r
    assert any("sub" in row for row in r["palette"]), r
