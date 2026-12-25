"""引用框（docs/help note_format）：rst 竖线行块、rst/md 引用块包成带“引用”标题和“复制”按钮的框，
复制的是引用文字；正文按正常文字显示（行内格式保留），不再带底色和左边线；嵌套引用与局部刷新不重复包。"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_browser_editor_smoke import _make_project, _run_browser  # noqa: E402

SCRIPT = """<script>window.addEventListener('load', function(){ setTimeout(function(){ var out={}; try {
  var panel = document.getElementById('nm-panel-render');
  var blocks = Array.from(panel.querySelectorAll('.nm-quoteblock'));
  out.n = blocks.length;
  out.labels = blocks.map(function(b){ return b.querySelector('.nm-quoteblock-label').textContent; });
  out.inner = blocks.map(function(b){ return b.lastElementChild.className || b.lastElementChild.tagName.toLowerCase(); });
  out.strong = !!panel.querySelector('.nm-quoteblock strong');
  out.link = !!panel.querySelector('.nm-quoteblock a[href="https://example.com"]');
  var body = blocks[0].lastElementChild;
  var cs = getComputedStyle(body);
  out.bg = cs.backgroundColor; out.borderLeft = cs.borderLeftWidth; out.color = cs.color;
  out.outerColor = getComputedStyle(panel.querySelector('p')).color;
  window.__copied = []; Object.defineProperty(navigator, 'clipboard', {configurable: true, value: {writeText: function(t){ window.__copied.push(t); return Promise.resolve(); }}});
  blocks.forEach(function(b){ b.querySelector('.nm-quoteblock-copy').click(); });
  setTimeout(function(){
    out.copied = window.__copied; out.btn = blocks[0].querySelector('.nm-quoteblock-copy').textContent;
    out.nestedWrapped = panel.querySelectorAll('.nm-quoteblock .nm-quoteblock').length;
    out.nestedBorder = (function(){ var inner = panel.querySelector('.nm-quoteblock blockquote blockquote, .nm-quoteblock .line-block .line-block'); return inner ? getComputedStyle(inner).borderLeftWidth : null; })();
    window.__nmEnhanceRenderPanel(panel);
    out.afterRerun = panel.querySelectorAll('.nm-quoteblock').length;
    document.title = JSON.stringify(out); }, 200);
} catch(e) { document.title = JSON.stringify({error: String(e)}); } }, 1500); });</script>"""


def test_rst_line_block_and_blockquote_get_quote_frame(tmp_path):
    ui = _make_project(
        tmp_path,
        "T\n=\n\n| 第一行 **粗体** 和 `链接 <https://example.com>`_\n| 第二行\n\n"
        "  引用块第一段\n\n  引用块第二段\n\n    内层引用\n",
        ext=".rst",
    )
    r = _run_browser(ui / "a.html", SCRIPT, budget_ms=12000)
    assert "error" not in r, r
    assert r["n"] == 2 and r["labels"] == ["引用", "引用"], r
    assert r["inner"] == ["line-block", "blockquote"], r
    assert r["strong"] and r["link"], r                 # 行内格式保留
    assert r["copied"][0] == "第一行 粗体 和 链接\n第二行", r
    assert r["copied"][1] == "引用块第一段\n\n引用块第二段\n\n内层引用", r
    assert r["btn"] == "已复制", r
    # 正文就是正常文字：没有自己的底色、左边线和变色的字
    assert r["bg"] == "rgba(0, 0, 0, 0)" and r["borderLeft"] == "0px", r
    assert r["color"] == r["outerColor"], r
    # 嵌套引用不再包一层，只留一道细线
    assert r["nestedWrapped"] == 0 and r["nestedBorder"] == "2px", r
    # 局部刷新再调一次不重复包
    assert r["afterRerun"] == 2, r


def test_markdown_blockquote_gets_quote_frame(tmp_path):
    ui = _make_project(
        tmp_path,
        "# T\n\n> 引用 **粗体** [链接](https://example.com)\n> 第二行\n>\n> > 内层\n\n正文\n",
        ext=".md",
    )
    r = _run_browser(ui / "a.html", SCRIPT, budget_ms=12000)
    assert "error" not in r, r
    assert r["n"] == 1 and r["inner"] == ["blockquote"], r
    assert r["strong"] and r["link"], r
    # md 的懒惰续行在渲染时就接成了一段：复制的是渲染后的文字（段落间空一行）
    assert r["copied"] == ["引用 粗体 链接第二行\n\n内层"], r
    assert r["nestedWrapped"] == 0 and r["afterRerun"] == 1, r
    assert r["bg"] == "rgba(0, 0, 0, 0)" and r["borderLeft"] == "0px", r


def test_quote_frame_assets_are_in_template():
    from notemanager.renderer import template
    src = open(template.__file__, encoding="utf-8").read()
    for needle in (
        "function nmEnhanceQuoteblocks", "function nmQuoteText", "nm-quoteblock-bar",
        ".nm-quoteblock-label {{", "#nm-panel-render .nm-quoteblock .line-block",
        "#nm-panel-render .nm-quoteblock blockquote .line-block {{",   # 引用块里的行块同一段引文
        "try {{ nmEnhanceQuoteblocks(panel); }}",
    ):
        assert needle in src, needle


SCRIPT_INNER = """<script>window.addEventListener('load', function(){ setTimeout(function(){ var out={}; try {
  var panel = document.getElementById('nm-panel-render');
  var frames = Array.from(panel.querySelectorAll('.nm-quoteblock'));
  out.n = frames.length;
  var innerLb = panel.querySelector('.nm-quoteblock blockquote > .line-block');
  var cs = innerLb ? getComputedStyle(innerLb) : null;
  out.innerLineBlock = cs ? [cs.borderLeftWidth, cs.paddingLeft, cs.paddingTop].join(' ') : null;
  out.label = panel.querySelector('.nm-quoteblock-label').textContent;
  out.labelGlyph = getComputedStyle(panel.querySelector('.nm-quoteblock-label'), '::before').content;
  out.li = panel.querySelectorAll('.nm-quoteblock li').length;
  var ul = panel.querySelector('.nm-quoteblock ul'); out.ulBorder = ul ? getComputedStyle(ul).borderLeftWidth : null;
  window.__copied = []; Object.defineProperty(navigator, 'clipboard', {configurable: true, value: {writeText: function(t){ window.__copied.push(t); return Promise.resolve(); }}});
  frames.forEach(function(b){ b.querySelector('.nm-quoteblock-copy').click(); });
  setTimeout(function(){ out.copied = window.__copied; document.title = JSON.stringify(out); }, 200);
} catch(e) { document.title = JSON.stringify({error: String(e)}); } }, 1500); });</script>"""


def test_indented_line_block_inside_blockquote_is_one_quote(tmp_path):
    """缩进写的 | 行被 docutils 解析成 blockquote 套 line-block：这是同一段引文，
    行块自己不再有边线与内边距（回归：框里多出一根竖线）；标题不带装饰引号。"""
    ui = _make_project(
        tmp_path,
        "T\n=\n\n正文：\n\n  | 第一行 **粗体**\n  | 第二行\n\n  | 另一段行块\n",
        ext=".rst",
    )
    r = _run_browser(ui / "a.html", SCRIPT_INNER, budget_ms=12000)
    assert "error" not in r, r
    assert r["n"] == 1, r                                   # 外层 blockquote 包一个框，里面的行块不另包
    assert r["innerLineBlock"] == "0px 0px 0px", r           # 无边线、无内边距
    assert r["label"] == "引用" and r["labelGlyph"] in ("none", "normal"), r
    # 两段行块在同一个引用块里，复制时按渲染文本逐行连起来
    assert r["copied"] == ["第一行 粗体\n第二行\n另一段行块"], r


def test_blockquote_with_lists_keeps_block_content(tmp_path):
    """竖线行块只允许行内标记（rst 标准），列表等块级内容要用缩进引用块；
    缩进引用块里的列表、嵌套引用照常渲染并留在同一个框里。"""
    ui = _make_project(
        tmp_path,
        "T\n=\n\n  引用里的列表：\n\n  * 第一项\n  * 第二项 **粗**\n\n      内层引用\n\n正文\n",
        ext=".rst",
    )
    r = _run_browser(ui / "a.html", SCRIPT_INNER, budget_ms=12000)
    assert "error" not in r, r
    assert r["n"] == 1 and r["li"] == 2 and r["ulBorder"] == "0px", r
    # 复制的是渲染文本：列表项之间空一行（innerText 对 li 的换行规则）
    assert r["copied"] == ["引用里的列表：\n\n第一项\n\n第二项 粗\n\n内层引用"], r
