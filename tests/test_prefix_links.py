"""带搜索前缀的链接（`文字 <grep:正则>`_ / [文字](dtag:数学)）在构建期解析成静态链接（docs/搜索策略说明.md）：
grep: 在工程源码里全文搜索——命中一处链到那一行（#L），几处给候选菜单，无命中/坏正则进诊断；
其它前缀走已有的 ref_targets；都解析不出来保留浏览器端搜索兜底。导出后照样可用。"""
from pathlib import Path

from notemanager.builder import full_build


def _project(tmp_path: Path, ext: str) -> Path:
    root = tmp_path / "p"
    root.mkdir()
    if ext == ".rst":
        a = "甲\n==\n\n- `单命中 <grep:斑马兽>`_\n- `多命中 <grep:RkValue>`_\n- `无命中 <grep:不存在的词xyz>`_\n- `坏正则 <grep:(>`_\n- `标签 <dtag:数学>`_\n- :ref:`grep <grep:斑马兽>` 角色也行\n"
    else:
        a = "# 甲\n\n- [单命中](grep:斑马兽)\n- [多命中](grep:RkValue)\n- [无命中](grep:不存在的词xyz)\n- [坏正则](grep:[)\n- [标签](dtag:数学)\n"
    (root / f"a{ext}").write_text(a, encoding="utf-8")
    (root / "b.md").write_text("---\ntags: [数学]\n---\n\n# 乙\n\n斑马兽。\n\nRkValue 一。\n", encoding="utf-8")
    (root / "c.md").write_text("# 丙\n\nRkValue 二。\n", encoding="utf-8")
    full_build(root)
    return root


def _diag(root: Path, ext: str) -> list[str]:
    return [l for l in (root / ".NoteManager" / "html" / "_diag" / "a.txt").read_text(encoding="utf-8").splitlines() if "引用" in l]


def test_prefix_links_rst(tmp_path):
    root = _project(tmp_path, ".rst")
    html = (root / ".NoteManager" / "html" / "a.html").read_text(encoding="utf-8")
    assert '<a class="reference external" href="b.html#L7">单命中</a>' in html, html      # 一处：直接链到那一行
    assert 'href="b.html#L9" data-nm-ref-candidates=' in html and "c.html#L3" in html     # 几处：候选菜单
    assert "&quot;label&quot;: &quot;b:9  RkValue 一。&quot;" in html, html                   # 候选带文件名和该行文字
    assert "<p>无命中</p>" in html and "<p>坏正则</p>" in html                            # 不留死链接
    assert 'href="b.html">标签</a>' in html                                             # dtag 构建期解析到乙
    assert '<a class="reference external" href="b.html#L7">grep</a> 角色也行' in html       # :ref: 角色同样可用
    d = "\n".join(_diag(root, ".rst"))
    assert "a.rst:4:3: info: 引用「单命中」→ b.html#L7" in d, d                           # 行号按源码配对
    assert "有 2 个候选" in d and "没有命中（不存在的词xyz）" in d and "正则无效" in d, d


def test_dtag_candidates_list_files_only(tmp_path):
    """dtag 多处命中：候选列表只列文件名，关键字在标题里说一次。"""
    root = tmp_path / "p"; root.mkdir()
    (root / "a.rst").write_text("甲\n==\n\n`标签 <dtag:数学>`_\n", encoding="utf-8")
    (root / "b.md").write_text("---\ntags: [数学]\n---\n\n# 乙\n", encoding="utf-8")
    (root / "c.md").write_text("---\ntags: [数学]\n---\n\n# 丙\n", encoding="utf-8")
    full_build(root)
    html = (root / ".NoteManager" / "html" / "a.html").read_text(encoding="utf-8")
    assert "&quot;b&quot;" in html and "&quot;c&quot;" in html, html
    assert 'data-nm-ref-query="dtag:数学"' in html, html                       # 菜单标题里要说清查的是什么
    assert "b — 数学" not in html, html


def test_prefix_links_md(tmp_path):
    root = _project(tmp_path, ".md")
    html = (root / ".NoteManager" / "html" / "a.html").read_text(encoding="utf-8")
    assert '<a href="b.html#L7">单命中</a>' in html, html
    assert 'href="b.html#L9" data-nm-ref-candidates=' in html, html
    assert "<li>无命中</li>" in html and "<li>坏正则</li>" in html, html
    assert 'href="b.html">标签</a>' in html, html
    d = "\n".join(_diag(root, ".md"))
    assert "a.md:3:9: info: 引用「单命中」→ b.html#L7" in d, d
    assert "正则无效" in d, d


def test_candidate_chooser_same_page_closes_and_highlights(tmp_path):
    """grep 多处命中 → 候选菜单：选本页的一行后菜单要关掉（以前 location.hash 变化不卸载页面，
    选择框留着），并高亮到那一行。"""
    import json
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _make_project, _run_browser
    src = "# 甲\n\n第一段斑马兽。\n\n- [多](grep:斑马兽)\n\n中间。\n\n第二段斑马兽。\n\n结尾。\n"
    ui = _make_project(tmp_path, src, ext=".md")
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('#nm-panel-render a[data-nm-ref-candidates]').click();
    setTimeout(function () {
      try {
        var btns = document.querySelectorAll('.nm-ref-choice-btn');
        out.n = btns.length;
        btns[1].click();
        setTimeout(function () {
          try {
            out.overlayAfter = !!document.querySelector('.nm-note-overlay');
            out.noteOpen = document.body.classList.contains('nm-note-open');
            out.hash = location.hash;
            var hl = document.querySelectorAll('.nm-ref-highlight');
            out.hl = Array.from(hl).map(function(e){return e.textContent.trim().slice(0,12)});
            out.top = hl.length ? Math.round(hl[0].getBoundingClientRect().top) : null;
            document.title = JSON.stringify(out);
          } catch (e) { document.title = JSON.stringify({error: String(e)}); }
        }, 1200);
      } catch (e) { document.title = JSON.stringify({error: String(e)}); }
    }, 600);
  } catch (e) { document.title = JSON.stringify({error: String(e)}); }
}, 1200); });
</script>"""
    r = _run_browser(ui / "a.html", script, budget_ms=12000)
    assert "error" not in r, r
    assert r["n"] == 2 and r["hash"] == "#L9", r
    assert r["overlayAfter"] is False and r["noteOpen"] is False, r
    assert r["hl"] == ["第二段斑马兽。"] and r["top"] is not None and -5 <= r["top"] <= 300, r
