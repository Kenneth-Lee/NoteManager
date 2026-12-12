from notemanager.indexer import filter_search_documents


def test_exact_chapter_and_word_boundary():
    entries = [
        {"type": "chapter", "title": "pi", "text": "pi", "path": "pi.html"},
        {"type": "chapter", "title": "acpi", "text": "acpi", "path": "acpi.html"},
        {"type": "chapter", "title": "Pivot", "text": "Pivot", "path": "pivot.html"},
    ]
    exact = filter_search_documents(entries, "chapter:^pi$")
    assert [e["path"] for e in exact] == ["pi.html"]

    whole = filter_search_documents(entries, r"chapter:\bpi\b")
    assert [e["path"] for e in whole] == ["pi.html"]


def test_markdown_keyword_ref_links():
    """md 的关键词链接（`[文字](dtag:…)`/`(index:…)`）在**构建期**解析（48cffff）。

    渲染阶段不动它（保持 href 原样），由 ref_resolver 解析成静态链接；目标不存在时退到
    浏览器端搜索兜底（`data-nm-keyword-ref`）。这里同时盯住两段契约。
    """
    from notemanager.builder import full_build
    from notemanager.renderer.md_renderer import render_md

    # 1) 单篇渲染：不解析，也不加兜底属性（解析要工程索引）
    body = render_md(
        "参见 [Linux 笔记](dtag:Linux) 和 [决策树](index:决策树)。\n",
        "note.md",
    )["body"]
    assert 'href="dtag:Linux"' in body and 'href="index:决策树"' in body
    assert "data-nm-keyword-ref" not in body

    # 2) 构建期：命中标签 → 静态链接；找不到 → 浏览器端搜索兜底
    import tempfile
    from pathlib import Path

    root = Path(tempfile.mkdtemp()) / "p"
    root.mkdir()
    (root / "a.md").write_text(
        "参见 [Linux 笔记](dtag:Linux) 和 [决策树](index:不存在的词xyz)。\n", encoding="utf-8"
    )
    (root / "b.md").write_text("---\ntags: [Linux]\n---\n\n# 乙\n", encoding="utf-8")
    full_build(root)
    html = (root / ".NoteManager" / "html" / "a.html").read_text(encoding="utf-8")
    assert 'href="b.html">Linux 笔记</a>' in html
    assert 'data-nm-keyword-ref="index:不存在的词xyz"' in html
    assert 'href="index:不存在的词xyz"' not in html
