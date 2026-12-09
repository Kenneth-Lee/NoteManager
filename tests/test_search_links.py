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
    """:ref:`grep <grep:gq>` 把搜索框语法当标签：错误信息要告诉用户搜索链接的写法。"""
    from notemanager.builder import full_build
    root = tmp_path / "project"
    root.mkdir()
    (root / "a.rst").write_text("标题\n====\n\n:ref:`grep <grep:gq>` 这是一个链接。\n", encoding="utf-8")
    full_build(root)
    diag = (root / ".NoteManager" / "html" / "_diag" / "a.txt").read_text(encoding="utf-8")
    assert "未解析" in diag and "`grep <nmr:grep:gq>`_" in diag and "nmr:search:" in diag, diag
    (root / "a.rst").write_text("标题\n====\n\n:ref:`grep <nmr:grep:gq>`\n", encoding="utf-8")
    full_build(root)
    diag = (root / ".NoteManager" / "html" / "_diag" / "a.txt").read_text(encoding="utf-8")
    assert "去掉角色写成 `grep <nmr:grep:gq>`_" in diag and "nmr:nmr:" not in diag, diag
