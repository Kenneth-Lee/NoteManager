"""主页径向图下方的“目录入口”区域：概要 + 相关目录 + 该目录的 index/README 正文。

目录入口按 index.rst、index.md、README.rst、README.md 的顺序找；正文嵌进主页时要改掉
相对链接（相对原页面 → 相对工程根），并去掉整页容器和重复的文档标题。"""

from __future__ import annotations

import json
import re
from pathlib import Path

from notemanager.builder import full_build
from notemanager.overview import _rebase_body_urls

import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))


def _project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    (root / "sub" / "deep").mkdir(parents=True)
    (root / "README.rst").write_text("项目入口\n========\n\n顶层说明。\n", encoding="utf-8")
    (root / "leaf.rst").write_text("叶子\n====\n\n内容\n", encoding="utf-8")
    (root / "sub" / "README.rst").write_text(
        "子目录入口\n==========\n\n这是子目录的入口正文，见 `叶子 <../leaf.html>`_。\n\n"
        ".. toctree::\n\n   deep\n",
        encoding="utf-8",
    )
    (root / "sub" / "deep" / "index.md").write_text("# 深层入口\n\n深层正文。\n", encoding="utf-8")
    full_build(root)
    return root


def _graph_data(html: str) -> dict:
    m = re.search(r'id="nm-dir-graph-data">(.*?)</script>', html, re.S)
    return json.loads(m.group(1).replace("\\u003c", "<"))


def test_overview_embeds_directory_index_notes(tmp_path):
    root = _project(tmp_path)
    html = (root / ".NoteManager" / "html" / "index.html").read_text(encoding="utf-8")
    data = _graph_data(html)
    assert data["index_doc"]["path"] == "README.html"

    def walk(node):
        yield node
        for child in node.get("children") or []:
            yield from walk(child)

    nodes = {n["path"]: n for n in walk(data)}
    sub = nodes["sub"]
    assert sub["index_doc"]["path"] == "sub/README.html"
    assert "子目录的入口正文" in sub["index_doc"]["body"]
    # index.md 也能作为目录入口（deep 只有 index.md）
    assert nodes["sub/deep"]["index_doc"]["path"] == "sub/deep/index.html"
    assert "深层正文" in nodes["sub/deep"]["index_doc"]["body"]

    # 主页上的初始面板（根目录）
    assert 'id="nm-dir-panel"' in html
    assert "项目入口" in html and "目录入口：" in html
    assert "相关目录" in html and ">sub<" in html.replace("</a>", "<")


def test_overview_index_body_is_rebased_and_dedented(tmp_path):
    root = _project(tmp_path)
    html = (root / ".NoteManager" / "html" / "index.html").read_text(encoding="utf-8")
    data = _graph_data(html)
    sub = next(n for n in [data] + list(data.get("children") or []) if n["path"] == "sub")
    body = sub["index_doc"]["body"]
    # 相对 sub/README.html 的 ../leaf.html 在主页面要写成 leaf.html
    assert 'href="leaf.html"' in body
    assert "../leaf.html" not in body
    assert "<main" not in body and "<h1" not in body


def test_rebase_body_urls_keeps_absolute_and_anchors():
    body = '<a href="#sec">a</a><a href="https://x.y/z">b</a><a href="/p/0/x.html">c</a><img src="p.png">'
    out = _rebase_body_urls(body, "dir/sub/README.html")
    assert 'href="#sec"' in out and 'href="https://x.y/z"' in out and 'href="/p/0/x.html"' in out
    assert 'src="dir/sub/p.png"' in out


def test_overview_panel_updates_on_drill_down(tmp_path):
    """真浏览器：点图上子目录节点后，面板换成该目录的入口文档。"""
    from test_browser_editor_smoke import _run_browser

    root = _project(tmp_path)
    ui = root / ".NoteManager" / "html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    function panelText() { var p = document.getElementById('nm-dir-panel'); return p ? p.textContent : ''; }
    out.before = panelText();
    var node = document.querySelector('a.nm-g-node[data-dir-path="sub"]');
    out.hasNode = !!node;
    if (node) node.dispatchEvent(new MouseEvent('click', {bubbles: true, cancelable: true}));
    setTimeout(function () {
      out.after = panelText();
      out.afterPath = (document.getElementById('nm-dir-panel') || {}).getAttribute
        ? document.getElementById('nm-dir-panel').getAttribute('data-dir-path') : '';
      out.childClickable = !!document.querySelector('#nm-dir-panel a.nm-dir-child[data-dir-path="sub/deep"]');
      var child = document.querySelector('#nm-dir-panel a.nm-dir-child[data-dir-path="sub/deep"]');
      if (child) child.dispatchEvent(new MouseEvent('click', {bubbles: true, cancelable: true}));
      setTimeout(function () {
        out.deep = panelText();
        document.title = JSON.stringify(out);
      }, 250);
    }, 250);
  } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
}, 300); });
</script>"""
    r = _run_browser(ui / "index.html", script, api_handler=lambda h: None, budget_ms=9000)
    assert not r.get("error"), r
    assert r["hasNode"] is True, r
    assert "项目入口" in r["before"], r
    assert r["afterPath"] == "sub", r
    assert "子目录入口" in r["after"] and "项目入口" not in r["after"], r
    assert r["childClickable"] is True, r
    assert "深层入口" in r["deep"], r
