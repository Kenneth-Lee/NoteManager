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
    assert "<p>无命中</p>" in html and "<p>坏正则</p>" in html                            # 不留死链接
    assert 'href="b.html">标签</a>' in html                                             # dtag 构建期解析到乙
    assert '<a class="reference external" href="b.html#L7">grep</a> 角色也行' in html       # :ref: 角色同样可用
    d = "\n".join(_diag(root, ".rst"))
    assert "a.rst:4:3: info: 引用「单命中」→ b.html#L7" in d, d                           # 行号按源码配对
    assert "有 2 个候选" in d and "没有命中（不存在的词xyz）" in d and "正则无效" in d, d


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
