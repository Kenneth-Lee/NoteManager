import pytest

from notemanager.renderer.md_renderer import render_md
from notemanager.renderer.rst_renderer import render_rst
from notemanager.table_editor import TableError, parse_table, serialize_table


def test_markdown_table_roundtrip_and_alignment():
    source = (
        "text\n"
        "| A | B |\n"
        "| :--- | ---: |\n"
        "| 1 | 2 |\n"
        "end\n"
    )
    table = parse_table(source, 2, ".md")
    assert table["start_line"] == 1
    assert table["end_line"] == 3
    assert table["header"] is True
    assert table["align"] == ["left", "right"]
    text = serialize_table(table)
    assert "| A | B |" in text
    assert "| :--- | ---: |" in text
    assert "| 1 | 2 |" in text


def test_rst_grid_table_roundtrip():
    source = (
        "text\n"
        "+---+---+\n"
        "| A | B |\n"
        "+===+===+\n"
        "| 1 | 2 |\n"
        "+---+---+\n"
        "end\n"
    )
    table = parse_table(source, 3, ".rst")
    assert table["format"] == "rst-grid"
    assert table["header"] is True
    assert table["rows"] == [["A", "B"], ["1", "2"]]
    text = serialize_table(table)
    assert "+=====+=====+" in text
    assert "| A " in text and "| 1 " in text


def test_rst_simple_table_is_normalized_to_grid():
    source = (
        "text\n"
        "=== ===\n"
        " A   B\n"
        "=== ===\n"
        " 1   2\n"
        "=== ===\n"
        "end\n"
    )
    table = parse_table(source, 3, ".rst")
    assert table["format"] == "rst-grid"
    assert table["rows"] == [["A", "B"], ["1", "2"]]
    text = serialize_table(table)
    assert text.startswith("+-----+-----+")
    assert "+=====+=====+" in text


def test_cursor_outside_table_fails():
    with pytest.raises(TableError):
        parse_table("just text\n", 0, ".md")


def test_rst_grid_without_header_is_readable():
    source = (
        "+---+---+\n"
        "| a | b |\n"
        "+---+---+\n"
        "| c | d |\n"
        "+---+---+\n"
    )
    table = parse_table(source, 1, ".rst")
    assert table["header"] is False
    assert table["rows"] == [["a", "b"], ["c", "d"]]


def test_markdown_loose_pipe_block_is_migrated():
    source = "| a | b |\n| c | d |\n"
    table = parse_table(source, 1, ".md")
    assert table["header"] is True
    assert table["rows"] == [["a", "b"], ["c", "d"]]
    assert "| --- | --- |" in serialize_table(table)


def test_grid_serialization_uses_cjk_display_width():
    from notemanager.renderer.rst_renderer import render_rst

    table = {
        "format": "rst-grid",
        "header": True,
        "align": ["default", "default"],
        "rows": [["列 1", "列 2"], ["asdfasdf", "asdfasdf"]],
    }
    text = serialize_table(table)
    result = render_rst(text)
    assert "Malformed table" not in "\n".join(result["warnings"])
    assert "<table>" in result["body"]


def test_cjk_grid_table_roundtrip_is_docutils_valid():
    source = (
        "+--------------------+----------+------------+\n"
        "| asdad              | sdf      | 现在可以了 |\n"
        "+====================+==========+============+\n"
        "| asdf               | asdf     |            |\n"
        "+--------------------+----------+------------+\n"
        "| 重要的是中文行不行 | 我不知道 |            |\n"
        "+--------------------+----------+------------+\n"
    )
    table = parse_table(source, 1, ".rst")
    text = serialize_table(table)
    result = render_rst(text)
    assert "Malformed table" not in "\n".join(result["warnings"])
    assert "重要的是中文行不行" in text


def test_misaligned_grid_table_can_be_recovered_for_editing():
    source = (
        "+----------+----------+\n"
        "| 列 1      | 列 2      |\n"
        "+==========+==========+\n"
        "| asdfasdf | asdfasdf |\n"
        "+----------+----------+\n"
    )
    table = parse_table(source, 1, ".rst")
    assert table["rows"] == [["列 1", "列 2"], ["asdfasdf", "asdfasdf"]]
    text = serialize_table(table)
    result = render_rst(text)
    assert "Malformed table" not in "\n".join(result["warnings"])


def test_markdown_multiline_cell_roundtrips_with_br():
    source = (
        "| A | B |\n"
        "| --- | --- |\n"
        "| 第一行<br>第二行 | x |\n"
    )
    table = parse_table(source, 2, ".md")
    assert table["rows"] == [["A", "B"], ["第一行\n第二行", "x"]]
    text = serialize_table(table)
    assert "| 第一行<br>第二行 | x |" in text
    assert parse_table(text, 2, ".md")["rows"] == table["rows"]
    body = render_md(text)["body"]
    assert "第一行<br>第二行" in body


def test_rst_grid_multiline_cells_render_line_breaks_and_roundtrip():
    rows = [["列 1", "列 2"], ["第一行\n第二行", "x\ny"], ["", "z"]]
    text = serialize_table({
        "format": "rst-grid",
        "header": True,
        "align": ["default", "default"],
        "rows": rows,
    })
    result = render_rst(text)
    assert "Malformed table" not in "\n".join(result["warnings"])
    assert "line-block" in result["body"]
    assert "第一行" in result["body"] and "第二行" in result["body"]
    assert parse_table(text, 2, ".rst")["rows"] == rows


def test_table_document_marks_markdown_capabilities_and_multiline():
    from notemanager.table_editor import parse_table_document

    source = "| A | B |\n| --- | --- |\n| 第一行<br>第二行 | x |\n"
    result = parse_table_document(source, 2, ".md")
    doc = result["document"]
    assert doc["format"] == "markdown"
    assert doc["n_rows"] == 2 and doc["n_cols"] == 2
    assert doc["header_rows"] == 1
    assert result["capabilities"]["spans"] is False
    assert result["capabilities"]["alignment"] is True
    cell = next(c for c in doc["cells"] if c["row"] == 1 and c["col"] == 0)
    assert cell["kind"] == "inline"
    assert cell["text"] == "第一行\n第二行"


def test_rst_grid_document_preserves_spans_and_roundtrips():
    from notemanager.table_editor import parse_table_document, serialize_table_document

    source = (
        "+---+---+---+\n"
        "| A | B | C |\n"
        "+===+===+===+\n"
        "| D | E | F |\n"
        "|   +---+---+\n"
        "|   | G     |\n"
        "+---+---+---+\n"
    )
    result = parse_table_document(source, 3, ".rst")
    doc = result["document"]
    assert doc["format"] == "rst-grid"
    assert doc["header_rows"] == 1
    by_pos = {(c["row"], c["col"]): c for c in doc["cells"]}
    assert by_pos[(1, 0)]["row_span"] == 2
    assert by_pos[(2, 1)]["col_span"] == 2
    written = serialize_table_document(doc)
    assert written["format_changed"] is False
    again = parse_table_document(written["text"], 3, ".rst")["document"]
    coords = lambda d: [(c["row"], c["col"], c["row_span"], c["col_span"], c["text"]) for c in d["cells"]]
    assert coords(again) == coords(doc)
    rendered = render_rst(written["text"])
    assert "Malformed table" not in "\n".join(rendered["warnings"])


def test_rst_directive_table_is_reported_as_unsupported_fallback():
    from notemanager.table_editor import TableUnsupported, parse_table_document

    source = (
        "Title\n"
        "=====\n\n"
        ".. list-table:: 示例\n"
        "   :header-rows: 1\n\n"
        "   * - A\n"
        "     - B\n"
        "   * - 1\n"
        "     - 2\n"
    )
    with pytest.raises(TableUnsupported) as excinfo:
        parse_table_document(source, 5, ".rst")
    assert "list-table" in str(excinfo.value)


def test_rst_block_cell_is_readonly_preserved_and_written_back():
    from notemanager.table_editor import parse_table_document, serialize_table_document

    source = (
        "+---------------+-----------+\n"
        "| first para    | **bold**  |\n"
        "|               | second    |\n"
        "| second para   |           |\n"
        "+===============+===========+\n"
        "| x             | y         |\n"
        "+---------------+-----------+\n"
    )
    result = parse_table_document(source, 2, ".rst")
    doc = result["document"]
    block = next(c for c in doc["cells"] if c["kind"] == "blocks")
    assert block["blocks"] == ["first para", "second para"]
    assert any(i["code"] == "cell_blocks_readonly" for i in result["issues"])
    written = serialize_table_document(doc)["text"]
    assert "first para" in written and "second para" in written
    assert parse_table_document(written, 2, ".rst")["document"]["cells"][0]["kind"] == "blocks"


def test_simple_table_document_reports_normalization():
    from notemanager.table_editor import parse_table_document, serialize_table_document

    source = "=== ===\n A   B\n=== ===\n 1   2\n=== ===\n"
    result = parse_table_document(source, 2, ".rst")
    assert result["document"]["format"] == "rst-simple"
    assert result["capabilities"]["normalize_on_write"] is True
    assert any(i["code"] == "normalize_format" for i in result["issues"])
    written = serialize_table_document(result["document"])
    assert written["format_changed"] is True
    assert written["text"].startswith("+-----+-----+")
