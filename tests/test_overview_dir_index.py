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
    body = (
        '<a href="#sec">a</a><a href="https://x.y/z">b</a>'
        '<a href="/p/0/x.html">c</a><img src="p.png">'
        '<div class="nm-drawio" data-nm-src="_static/d.drawio"></div>'
    )
    out = _rebase_body_urls(body, "dir/sub/README.html")
    assert 'href="#sec"' in out and 'href="https://x.y/z"' in out and 'href="/p/0/x.html"' in out
    assert 'src="dir/sub/p.png"' in out
    assert 'data-nm-src="dir/sub/_static/d.drawio"' in out


def test_overview_embeds_long_index_without_truncation(tmp_path):
    """超过旧 24KB 上限的目录 index 文档也应完整内嵌，不截断、不留断标签或截断提示。"""
    root = tmp_path / "long-proj"
    (root / "sub").mkdir(parents=True)
    sections = [
        f"## 章节 {i}\n\n" + ("这是一段用于凑足体积的目录说明文本，验证完整内嵌不截断。" * 10)
        for i in range(45)
    ]
    long_md = (
        "# 超长子目录入口\n\n"
        + "\n\n".join(sections)
        + "\n\n## 尾部完整目录表\n\n| 模块 | 说明 |\n| --- | --- |\n| tail-sentinel-module | 末尾完整保留 |\n"
    )
    assert len(long_md.encode("utf-8")) > 30000
    (root / "sub" / "index.md").write_text(long_md, encoding="utf-8")
    full_build(root)

    html = (root / ".NoteManager" / "html" / "index.html").read_text(encoding="utf-8")
    data = _graph_data(html)
    sub = next(c for c in data["children"] if c["path"] == "sub")
    body = sub["index_doc"]["body"]
    assert len(body.encode("utf-8")) > 30000
    assert "tail-sentinel-module" in body
    assert "末尾完整保留" in body
    assert "truncated" not in sub["index_doc"]
    assert "nm-dir-index-more" not in html


def test_sidebar_tree_open_button_active_highlight_and_key_o(tmp_path):
    """真浏览器：侧栏目录行 → 按钮不翻转折叠态即可进入子目录主页并高亮当前目录；
    切换时动态增强代码块/引用块；按 o 支持打开所选子目录主页并在当前目录阅读入口笔记。"""
    from test_browser_editor_smoke import _run_browser

    root = tmp_path / "proj-nav"
    (root / "alpha").mkdir(parents=True)
    (root / "beta").mkdir(parents=True)
    (root / "index.md").write_text("# 根首页\n\n根说明。\n", encoding="utf-8")
    (root / "alpha" / "index.md").write_text(
        "# Alpha 主页\n\n> Alpha 引用摘要\n\n```python\nprint('alpha-ok')\n```\n",
        encoding="utf-8",
    )
    (root / "beta" / "index.md").write_text("# Beta 主页\n\nBeta 正文。\n", encoding="utf-8")
    full_build(root)

    ui = root / ".NoteManager" / "html"
    landing_html = (ui / "index.html").read_text(encoding="utf-8")
    assert 'data-nm-open-dir="alpha"' in landing_html
    assert 'data-nm-open-dir="beta"' in landing_html

    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var alphaLi = document.querySelector('li.nm-dir[data-nm-dir="alpha"]');
    var alphaDetails = alphaLi.querySelector('details');
    var alphaSummary = alphaDetails.querySelector('summary');
    var alphaBtn = alphaSummary.querySelector('.nm-tree-open[data-nm-open-dir="alpha"]');
    out.hasBtn = !!alphaBtn;
    out.openBefore = alphaDetails.open;

    // 1. 点击 alpha 目录行右侧 → 按钮：不展开 details，右侧切到 alpha 主页并激活高亮 + 代码/引用增强
    alphaBtn.dispatchEvent(new MouseEvent('click', {bubbles: true, cancelable: true}));
    setTimeout(function () {
      var panel = document.getElementById('nm-dir-panel');
      out.openAfterClick = alphaDetails.open;
      out.panelPathAfterBtn = panel.getAttribute('data-dir-path');
      out.hashAfterBtn = location.hash;
      out.alphaActive = alphaSummary.classList.contains('nm-dir-active');
      out.hasCodeblock = !!panel.querySelector('.nm-codeblock');
      out.hasQuoteblock = !!panel.querySelector('.nm-quoteblock');

      // 2. 点「⌂ 根」回根主页：清除侧边栏激活高亮
      document.getElementById('nm-dir-root').click();
      setTimeout(function () {
        out.alphaActiveAtRoot = alphaSummary.classList.contains('nm-dir-active');

        // 3. 侧边栏焦点下 j 移到 alpha，按 o 打开 alpha 主页
        var sidebar = document.querySelector('.nm-sidebar');
        sidebar.focus();
        sidebar.dispatchEvent(new KeyboardEvent('keydown', {key: 'j', bubbles: true, cancelable: true}));
        sidebar.dispatchEvent(new KeyboardEvent('keydown', {key: 'o', bubbles: true, cancelable: true}));
        setTimeout(function () {
          out.panelAfterSidebarO = panel.getAttribute('data-dir-path');

          // 4. 信息区焦点下 j 移到 beta，第一次 o 进入 beta 主页，第二次 o 点击 beta 的“作为笔记阅读”
          sidebar.blur();
          document.body.focus();
          document.dispatchEvent(new KeyboardEvent('keydown', {key: 'j', bubbles: true, cancelable: true}));
          document.dispatchEvent(new KeyboardEvent('keydown', {key: 'o', bubbles: true, cancelable: true}));
          setTimeout(function () {
            out.panelAfterInfoO = panel.getAttribute('data-dir-path');
            var betaSummary = document.querySelector('li.nm-dir[data-nm-dir="beta"] > details > summary');
            out.betaActive = betaSummary.classList.contains('nm-dir-active');
            out.alphaStillActive = alphaSummary.classList.contains('nm-dir-active');
            var readLink = panel.querySelector('.nm-dir-index-read');
            var readClickedHref = '';
            if (readLink) {
              readLink.click = function () {
                readClickedHref = readLink.getAttribute('href') || '';
              };
            }
            document.dispatchEvent(new KeyboardEvent('keydown', {key: 'o', bubbles: true, cancelable: true}));
            out.readClickedHref = readClickedHref;
            document.title = JSON.stringify(out);
          }, 200);
        }, 200);
      }, 150);
    }, 200);
  } catch (e) {
    out.error = String(e);
    document.title = JSON.stringify(out);
  }
}, 400); });
</script>"""
    r = _run_browser(ui / "index.html", script)
    assert not r.get("error"), r
    assert r["hasBtn"] is True, r
    assert r["openBefore"] is False and r["openAfterClick"] is False, r
    assert r["panelPathAfterBtn"] == "alpha", r
    assert r["hashAfterBtn"] == "#nm-dir=alpha", r
    assert r["alphaActive"] is True, r
    assert r["hasCodeblock"] is True and r["hasQuoteblock"] is True, r
    assert r["alphaActiveAtRoot"] is False, r
    assert r["panelAfterSidebarO"] == "alpha", r
    assert r["panelAfterInfoO"] == "beta", r
    assert r["betaActive"] is True and r["alphaStillActive"] is False, r
    assert r["readClickedHref"] == "beta/index.html", r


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
