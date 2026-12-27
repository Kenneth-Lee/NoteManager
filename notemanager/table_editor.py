"""Parse and serialize Markdown/reST tables as a document table model.

The model is a coordinate-addressed document table (``TableDoc``) that keeps
raw inline/block source text, optional row/column spans, table header rows and
per-column alignment.  Markdown pipe tables and reST grid/simple tables are
format adapters on top of that model; the editor never touches source syntax
directly.
"""

from __future__ import annotations

import io
import re
import unicodedata
from typing import Iterable

from notemanager import i18n

_ALIGN_RE = re.compile(r"^:?-{3,}:?$")
_GRID_BORDER_RE = re.compile(r"^\+(?:[-=]+\+)+$")
_MD_SPLIT_RE = re.compile(r"(?<!\\)\|")
_MD_BR_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)
_SIMPLE_BORDER_RE = re.compile(r"^(?:=+ +)+=+$")
_RST_TABLE_DIRECTIVE_RE = re.compile(r"^(\s*)\.\.\s+(list-table|csv-table|table)::")
_RST_TABLE_DIRECTIVE_NAMES = {"list-table", "csv-table", "table"}


class TableError(ValueError):
    """A table operation failed."""


class TableNotFound(TableError):
    """The cursor is not inside a recognised table block."""


class TableUnsupported(TableError):
    """A table was found, but this version cannot edit it graphically."""

    def __init__(self, message: str, location: dict | None = None):
        super().__init__(message)
        self.location = location


class TableWriteError(TableError):
    """A document cannot be represented by the target source format."""

    def __init__(self, message: str, issues: list[dict] | None = None):
        super().__init__(message)
        self.issues = issues or []


def _lines(content: str) -> list[str]:
    return str(content or "").replace("\r\n", "\n").replace("\r", "\n").splitlines()


def _issue(level: str, code: str, message: str, **extra) -> dict:
    out = {"level": level, "code": code, "message": message}
    out.update(extra)
    return out


def _capabilities(format_name: str, *, normalize_on_write: bool = False) -> dict:
    if format_name == "markdown":
        return {
            "spans": False,
            "multiline": True,
            "blocks": False,
            "caption": False,
            "column_width": False,
            "alignment": True,
            "fallback_required": False,
            "normalize_on_write": normalize_on_write,
        }
    return {
        "spans": True,
        "multiline": True,
        "blocks": True,
        "caption": False,
        "column_width": False,
        "alignment": False,
        "fallback_required": False,
        "normalize_on_write": normalize_on_write,
    }


# ---------------------------------------------------------------------------
# Markdown pipe tables
# ---------------------------------------------------------------------------

def _md_has_pipe(line: str) -> bool:
    return "|" in line


def _md_cells(line: str) -> list[str]:
    text = line.strip()
    if text.startswith("|"):
        text = text[1:]
    if text.endswith("|") and not text.endswith("\\|"):
        text = text[:-1]
    return [
        _MD_BR_RE.sub("\n", part.strip().replace("\\|", "|"))
        for part in _MD_SPLIT_RE.split(text)
    ]


def _md_delimiter(line: str) -> list[str] | None:
    cells = _md_cells(line)
    if len(cells) < 2 or not all(_ALIGN_RE.match(c) for c in cells):
        return None
    return cells


def _md_alignment(spec: str) -> str:
    left = spec.startswith(":")
    right = spec.endswith(":")
    if left and right:
        return "center"
    if right:
        return "right"
    if left:
        return "left"
    return "default"


def _md_block(lines: list[str], cursor: int) -> tuple[int, int] | None:
    n = len(lines)
    for start in range(0, max(0, n - 1)):
        if not _md_has_pipe(lines[start]):
            continue
        delim = _md_delimiter(lines[start + 1]) if start + 1 < n else None
        if not delim:
            continue
        end = start + 2
        while end < n and _md_has_pipe(lines[end]) and not _md_delimiter(lines[end]):
            end += 1
        final = end - 1
        if start <= cursor <= final:
            return start, final
    return None


def _md_loose_block(lines: list[str], cursor: int) -> tuple[int, int] | None:
    """Find a pipe block even when the delimiter row is missing."""
    n = len(lines)
    if not (0 <= cursor < n):
        return None
    start = cursor
    while start > 0 and _md_has_pipe(lines[start - 1]):
        start -= 1
    end = cursor
    while end + 1 < n and _md_has_pipe(lines[end + 1]):
        end += 1
    if start == end:
        return None
    for line in lines[start:end + 1]:
        if _md_delimiter(line):
            return None
        if line.count("|") < 2 and not (line.strip().startswith("|") or line.strip().endswith("|")):
            return None
    return start, end


def _md_html_table_at(lines: list[str], cursor: int) -> tuple[int, int] | None:
    start = None
    for i, line in enumerate(lines):
        low = line.lower()
        if start is None and "<table" in low:
            start = i
        if start is not None and "</table>" in low:
            if start <= cursor <= i:
                return start, i
            start = None
    return None


def _matrix_to_document(rows: list[list[str]], *, format_name: str,
                        start: int, end: int, original: str,
                        header_rows: int = 1,
                        align: list[str] | None = None) -> dict:
    n_cols = max((len(r) for r in rows), default=0)
    if n_cols <= 0:
        raise TableError(i18n.t("table.err.empty"))
    cols = align if align is not None else ["default"] * n_cols
    cols = (list(cols) + ["default"] * n_cols)[:n_cols]
    cells = []
    for r, row in enumerate(rows):
        for c in range(n_cols):
            value = row[c] if c < len(row) else ""
            cells.append({
                "row": r, "col": c,
                "row_span": 1, "col_span": 1,
                "kind": "inline",
                "text": str(value),
            })
    return {
        "format": format_name,
        "source": {
            "start_line": start,
            "end_line": end,
            "indent": 0,
            "original": original,
        },
        "n_rows": len(rows),
        "n_cols": n_cols,
        "header_rows": header_rows,
        "columns": [{"align": a, "width": None} for a in cols],
        "cells": cells,
        "caption": None,
        "issues": [],
    }


def _parse_markdown_document(lines: list[str], cursor: int) -> tuple[dict, dict, list[dict]]:
    html_range = _md_html_table_at(lines, cursor)
    if html_range:
        start, end = html_range
        raise TableUnsupported(
            i18n.t("table.err.html_unsupported", start=start + 1, end=end + 1),
            location={"start_line": start, "end_line": end},
        )
    block = _md_block(lines, cursor)
    loose = False
    if not block:
        block = _md_loose_block(lines, cursor)
        loose = block is not None
    if not block:
        raise TableNotFound(i18n.t("table.err.not_in_md"))
    start, end = block
    if loose:
        header = _md_cells(lines[start])
        align = ["default"] * len(header)
        rows = [header]
        for line in lines[start + 1:end + 1]:
            cells = _md_cells(line)
            if len(cells) != len(header):
                raise TableError(i18n.t("table.err.md_col_mismatch"))
            rows.append(cells)
    else:
        header = _md_cells(lines[start])
        delim = _md_delimiter(lines[start + 1])
        if not delim:
            raise TableError(i18n.t("table.err.md_no_delim"))
        if len(header) != len(delim):
            raise TableError(i18n.t("table.err.md_header_delim_mismatch"))
        align = [_md_alignment(c) for c in delim]
        rows = [header]
        for line in lines[start + 2:end + 1]:
            cells = _md_cells(line)
            if len(cells) != len(header):
                raise TableError(i18n.t("table.err.md_col_mismatch"))
            rows.append(cells)
    doc = _matrix_to_document(
        rows,
        format_name="markdown",
        start=start,
        end=end,
        original="\n".join(lines[start:end + 1]),
        header_rows=1,
        align=align,
    )
    issues = []
    if loose:
        message = i18n.t("table.issue.md_loose_normalized")
        issues.append(_issue("info", "normalize_format", message))
        doc["issues"] = list(issues)
    caps = _capabilities("markdown", normalize_on_write=loose)
    return doc, caps, issues


# ---------------------------------------------------------------------------
# reST grid / simple tables
# ---------------------------------------------------------------------------

def _grid_is_border(line: str) -> bool:
    return bool(_GRID_BORDER_RE.match(line.strip()))


def _grid_border_with_equals(line: str) -> bool:
    return _grid_is_border(line) and "=" in line


def _grid_partial_border(line: str) -> bool:
    text = line.strip()
    if not text or "+" not in text:
        return False
    return all(ch in "+-=| " for ch in text)


def _grid_table_line(line: str) -> bool:
    text = line.strip()
    if not text:
        return False
    return _grid_is_border(text) or text.startswith("|") or _grid_partial_border(text)


def _grid_block(lines: list[str], cursor: int) -> tuple[int, int] | None:
    n = len(lines)
    for start in range(n):
        if not _grid_is_border(lines[start]):
            continue
        end = start
        while end + 1 < n and _grid_table_line(lines[end + 1]):
            end += 1
        if start <= cursor <= end:
            return start, end
    return None


def _simple_spans(line: str) -> list[tuple[int, int]] | None:
    text = line.rstrip()
    if not _SIMPLE_BORDER_RE.match(text.strip()):
        return None
    spans = []
    for m in re.finditer(r"=+", text):
        spans.append((m.start(), m.end()))
    return spans if len(spans) >= 2 else None


def _simple_block(lines: list[str], cursor: int) -> tuple[int, int] | None:
    n = len(lines)
    if not (0 <= cursor < n):
        return None
    top = cursor
    while top > 0 and lines[top - 1].strip():
        top -= 1
    bottom = cursor
    while bottom + 1 < n and lines[bottom + 1].strip():
        bottom += 1
    borders = [i for i in range(top, bottom + 1) if _simple_spans(lines[i])]
    if len(borders) < 2 or not (borders[0] <= cursor <= borders[-1]):
        return None
    return borders[0], borders[-1]


def _rst_directive_table_at(lines: list[str], cursor: int) -> tuple[str, int, int] | None:
    for i, line in enumerate(lines):
        m = _RST_TABLE_DIRECTIVE_RE.match(line)
        if not m:
            continue
        base_indent = len(m.group(1))
        last = i
        j = i + 1
        while j < len(lines):
            raw = lines[j]
            if not raw.strip():
                j += 1
                continue
            indent = len(raw) - len(raw.lstrip(" "))
            if indent <= base_indent:
                break
            last = j
            j += 1
        if i <= cursor <= last:
            return m.group(2), i, last
    return None


def _docutils_grid_document(block_text: str, *, format_name: str,
                            start: int, end: int, indent: int,
                            original: str) -> dict:
    from docutils import nodes
    from docutils.core import publish_doctree
    from notemanager.renderer import rst_renderer as R

    R._ensure_roles_registered()
    processed, _ = R._strip_unsupported_roles(block_text)
    settings = {
        "report_level": 5,
        "halt_level": 6,
        "file_insertion_enabled": False,
        "raw_enabled": True,
        "syntax_highlight": "short",
        "warning_stream": io.StringIO(),
    }
    document = publish_doctree(processed, source_path="<table>", settings_overrides=settings)
    table = next(document.findall(nodes.table), None)
    if table is None:
        raise TableError(i18n.t("table.err.rst_parse_failed"))

    def raw_node(node: nodes.Node) -> str:
        raw = getattr(node, "rawsource", "")
        if raw:
            return str(raw).strip("\n")
        if isinstance(node, nodes.Text):
            return str(node)
        if isinstance(node, nodes.line_block):
            return "\n".join(raw_node(c) or c.astext() for c in node.children)
        if isinstance(node, nodes.paragraph):
            return "".join(raw_node(c) for c in node.children) or node.astext()
        if isinstance(node, nodes.Element) and node.children:
            return "".join(raw_node(c) for c in node.children) or node.astext()
        return node.astext()

    def cell_from_entry(entry: nodes.entry, row: int, col: int) -> dict:
        row_span = int(entry.get("morerows") or 0) + 1
        col_span = int(entry.get("morecols") or 0) + 1
        children = [c for c in entry.children if not isinstance(c, nodes.label)]
        if not children:
            kind, text, blocks = "inline", "", None
        elif len(children) == 1 and isinstance(children[0], nodes.paragraph):
            kind, text, blocks = "inline", raw_node(children[0]), None
        elif len(children) == 1 and isinstance(children[0], nodes.line_block):
            lines = [raw_node(line) or line.astext() for line in children[0].children]
            kind, text, blocks = "inline", "\n".join(lines), None
        else:
            blocks = [raw_node(c) for c in children]
            kind = "blocks"
            text = "\n\n".join(blocks)
            if not blocks:
                kind, text, blocks = "inline", "", None
        cell = {
            "row": row, "col": col,
            "row_span": row_span, "col_span": col_span,
            "kind": kind,
            "text": text,
        }
        if blocks is not None:
            cell["blocks"] = blocks
        return cell

    parts = [c for tg in table.findall(nodes.tgroup) for c in tg.children]
    row_entries: list[tuple[nodes.Element, bool]] = []
    for part in parts:
        if isinstance(part, nodes.thead):
            for row in part.children:
                if isinstance(row, nodes.row):
                    row_entries.append((row, True))
        elif isinstance(part, nodes.tbody):
            for row in part.children:
                if isinstance(row, nodes.row):
                    row_entries.append((row, False))
    if not row_entries:
        raise TableError(i18n.t("table.err.rst_empty"))
    header_rows = 0
    for _, is_head in row_entries:
        if is_head:
            header_rows += 1
        else:
            break
    tg = next(table.findall(nodes.tgroup), None)
    n_cols = int(tg.get("cols") or 0) if tg is not None else 0
    n_rows = len(row_entries)
    occupied: set[tuple[int, int]] = set()
    cells: list[dict] = []
    for r, (row, _is_head) in enumerate(row_entries):
        c = 0
        entries = [e for e in row.children if isinstance(e, nodes.entry)]
        for entry in entries:
            while (r, c) in occupied:
                c += 1
            cell = cell_from_entry(entry, r, c)
            cells.append(cell)
            for rr in range(r, min(n_rows, r + cell["row_span"])):
                for cc in range(c, c + cell["col_span"]):
                    occupied.add((rr, cc))
            c += cell["col_span"]
    # Fill any holes left by an unusual table shape.
    for r in range(n_rows):
        for c in range(max(n_cols, max((x["col"] + x["col_span"] for x in cells), default=0))):
            if (r, c) not in occupied:
                cells.append({
                    "row": r, "col": c, "row_span": 1, "col_span": 1,
                    "kind": "inline", "text": "",
                })
                occupied.add((r, c))
    if not n_cols:
        n_cols = max((x["col"] + x["col_span"] for x in cells), default=0)
    cells.sort(key=lambda x: (x["row"], x["col"]))
    doc = {
        "format": format_name,
        "source": {
            "start_line": start,
            "end_line": end,
            "indent": indent,
            "original": original,
        },
        "n_rows": n_rows,
        "n_cols": n_cols,
        "header_rows": header_rows,
        "columns": [{"align": "default", "width": None} for _ in range(n_cols)],
        "cells": cells,
        "caption": None,
        "issues": [],
    }
    return doc


def _legacy_grid_rows(lines: list[str], start: int, end: int) -> list[list[str]]:
    """Recover a misaligned no-span grid table (kept for hand-edited files)."""
    first = lines[start].strip()
    boundaries = [i for i, ch in enumerate(first) if ch == "+"]
    if len(boundaries) < 2:
        raise TableError(i18n.t("table.err.rst_border"))
    width = len(boundaries) - 1
    before: list[list[str]] = []
    after: list[list[str]] = []
    seen_header = False
    current: list[list[str]] = []

    def flush() -> None:
        if not current:
            return
        row = []
        for column in range(width):
            cell_lines = [cells[column] for cells in current]
            while cell_lines and cell_lines[-1] == "":
                cell_lines.pop()
            if (len(cell_lines) >= 2 and
                    all(line == "|" or line.startswith("| ") for line in cell_lines)):
                row.append("\n".join(line[2:] if line.startswith("| ") else "" for line in cell_lines))
            else:
                row.append("\n".join(cell_lines))
        (after if seen_header else before).append(row)
        current.clear()

    for raw in lines[start + 1:end + 1]:
        line = raw.strip()
        if _grid_is_border(line):
            flush()
            if _grid_border_with_equals(line):
                seen_header = True
            continue
        if not line.startswith("|") or not line.endswith("|"):
            raise TableError(i18n.t("table.err.rst_grid_row"))
        cells = _grid_cells_by_display(line, boundaries)
        if cells is None:
            cells = [cell.strip() for cell in line[1:-1].split("|")]
            if len(cells) != width:
                raise TableError(i18n.t("table.err.legacy_no_span"))
        current.append(cells)
    flush()
    rows = (before if seen_header else []) + (after if seen_header else before)
    if not rows:
        raise TableError(i18n.t("table.err.rst_empty"))
    return rows


def _parse_rst_document(lines: list[str], cursor: int) -> tuple[dict, dict, list[dict]]:
    directive = _rst_directive_table_at(lines, cursor)
    if directive:
        name, start, end = directive
        raise TableUnsupported(
            i18n.t("table.err.rst_directive_unsupported", name=name, start=start + 1, end=end + 1),
            location={"start_line": start, "end_line": end},
        )
    block = _grid_block(lines, cursor)
    kind = "rst-grid"
    if not block:
        block = _simple_block(lines, cursor)
        kind = "rst-simple"
    if not block:
        raise TableNotFound(i18n.t("table.err.not_in_rst"))
    start, end = block
    raw_lines = lines[start:end + 1]
    non_empty = [ln for ln in raw_lines if ln.strip()]
    indent = min((len(ln) - len(ln.lstrip(" ")) for ln in non_empty), default=0)
    block_text = "\n".join(ln[indent:] if ln.strip() else "" for ln in raw_lines)
    original = "\n".join(raw_lines)
    try:
        doc = _docutils_grid_document(
            block_text,
            format_name=kind,
            start=start,
            end=end,
            indent=indent,
            original=original,
        )
    except TableError:
        if kind == "rst-grid":
            rows = _legacy_grid_rows(lines, start, end)
            doc = _matrix_to_document(
                rows,
                format_name=kind,
                start=start,
                end=end,
                original=original,
                header_rows=1 if any(_grid_border_with_equals(ln) for ln in raw_lines) else 0,
            )
            doc["source"]["indent"] = indent
        else:
            raise TableError(i18n.t("table.err.rst_simple_failed"))
    issues: list[dict] = []
    caps = _capabilities(kind, normalize_on_write=(kind == "rst-simple"))
    if kind == "rst-simple":
        issues.append(_issue("info", "normalize_format", i18n.t("table.issue.simple_to_grid")))
    has_blocks = any(c["kind"] != "inline" for c in doc["cells"])
    if has_blocks:
        issues.append(_issue("info", "cell_blocks_readonly", i18n.t("table.issue.blocks_readonly")))
    doc["issues"] = list(issues)
    return doc, caps, issues


# ---------------------------------------------------------------------------
# Public parse helpers
# ---------------------------------------------------------------------------

def parse_table_document(content: str, line: int, ext: str) -> dict:
    """Parse the table containing ``line`` into the document table model."""
    lines = _lines(content)
    if not lines:
        raise TableError(i18n.t("table.err.source_empty"))
    try:
        cursor = int(line)
    except (TypeError, ValueError):
        raise TableError(i18n.t("table.err.bad_line"))
    if cursor < 0 or cursor >= len(lines):
        raise TableError(i18n.t("table.err.line_oob"))
    suffix = (ext or "").lower()
    if suffix in (".md", ".markdown", ".mdown"):
        doc, caps, issues = _parse_markdown_document(lines, cursor)
    elif suffix in (".rst", ".txt"):
        doc, caps, issues = _parse_rst_document(lines, cursor)
    else:
        raise TableError(i18n.t("table.err.unsupported_ext"))
    return {"status": "ok", "document": doc, "capabilities": caps, "issues": issues}


def parse_table(content: str, line: int, ext: str) -> dict:
    """Legacy flat parser used by older callers/tests."""
    result = parse_table_document(content, line, ext)
    doc = result["document"]
    fmt = doc["format"]
    if fmt == "markdown":
        legacy_format = "markdown"
    elif fmt in ("rst-grid", "rst-simple"):
        legacy_format = "rst-grid"
    else:
        raise TableError(i18n.t("table.err.unsupported_fmt"))
    if any(c.get("row_span", 1) > 1 or c.get("col_span", 1) > 1 for c in doc["cells"]):
        raise TableError(i18n.t("table.err.legacy_span"))
    if any(c.get("kind", "inline") != "inline" for c in doc["cells"]):
        raise TableError(i18n.t("table.err.legacy_blocks"))
    rows = [["" for _ in range(doc["n_cols"])] for _ in range(doc["n_rows"])]
    for cell in doc["cells"]:
        rows[cell["row"]][cell["col"]] = cell.get("text", "")
    return {
        "start_line": doc["source"]["start_line"],
        "end_line": doc["source"]["end_line"],
        "format": legacy_format,
        "header": bool(doc.get("header_rows")),
        "align": [c.get("align", "default") for c in doc.get("columns", [])],
        "rows": rows,
    }


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------

def _display_width(text: str) -> int:
    """Terminal/monospace display width, counting CJK as double width."""
    width = 0
    for ch in str(text):
        if unicodedata.combining(ch):
            continue
        width += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return width


def _pad_display(text: str, width: int) -> str:
    text = str(text)
    return text + " " * max(0, width - _display_width(text))


def _char_index_at_display(line: str, target: int) -> int | None:
    width = 0
    for index, ch in enumerate(line):
        if width == target:
            return index
        width += _display_width(ch)
    return len(line) if width == target else None


def _grid_cells_by_display(line: str, boundaries: list[int]) -> list[str] | None:
    indexes = [_char_index_at_display(line, pos) for pos in boundaries]
    if any(index is None for index in indexes):
        return None
    chars = list(line)
    if any(index >= len(chars) or chars[index] != "|" for index in indexes):
        return None
    return [
        line[indexes[i] + 1:indexes[i + 1]].strip()
        for i in range(len(indexes) - 1)
    ]


def _cell_lines(value) -> list[str]:
    return str(value).replace("\r\n", "\n").replace("\r", "\n").split("\n")


def _normalize_rows(rows, columns: int) -> list[list[str]]:
    out = []
    for row in rows:
        values = [
            str(v).replace("\r\n", "\n").replace("\r", "\n")
            for v in (row or [])
        ]
        values = (values + [""] * columns)[:columns]
        out.append(values)
    return out


def _document_from_legacy(data: dict) -> dict:
    fmt = str(data.get("format") or "").lower()
    if fmt == "markdown":
        doc_format = "markdown"
    elif fmt in ("rst-grid", "rst-simple"):
        doc_format = "rst-grid"
    else:
        raise TableError(i18n.t("table.err.unsupported_fmt"))
    raw_rows = data.get("rows") or []
    columns = max(1, len(raw_rows[0]) if raw_rows else 1)
    rows = _normalize_rows(raw_rows, columns)
    if not rows:
        raise TableError(i18n.t("table.err.empty"))
    align = list(data.get("align") or [])
    align = (align + ["default"] * columns)[:columns]
    return {
        "format": doc_format,
        "source": {"start_line": 0, "end_line": 0, "indent": 0, "original": ""},
        "n_rows": len(rows),
        "n_cols": columns,
        "header_rows": 1 if data.get("header", True) else 0,
        "caption": None,
        "columns": [{"align": a, "width": None} for a in align],
        "cells": [
            {
                "row": r, "col": c, "row_span": 1, "col_span": 1,
                "kind": "inline", "text": str(row[c]),
            }
            for r, row in enumerate(rows)
            for c in range(columns)
        ],
        "issues": [],
    }


def _normalize_document(data: dict) -> dict:
    if not isinstance(data, dict):
        raise TableError(i18n.t("table.err.bad_payload"))
    if "document" in data and isinstance(data["document"], dict):
        data = data["document"]
    if "rows" in data and "cells" not in data:
        return _document_from_legacy(data)
    fmt = str(data.get("format") or "").lower()
    if fmt not in ("markdown", "rst-grid", "rst-simple"):
        raise TableError(i18n.t("table.err.unsupported_fmt"))
    try:
        n_rows = int(data.get("n_rows") or 0)
        n_cols = int(data.get("n_cols") or 0)
    except (TypeError, ValueError):
        raise TableError(i18n.t("table.err.bad_dimensions"))
    if n_rows <= 0 or n_cols <= 0:
        raise TableError(i18n.t("table.err.empty"))
    header_rows = int(data.get("header_rows") or 0)
    if header_rows < 0:
        header_rows = 0
    columns = []
    raw_cols = data.get("columns") or []
    for c in range(n_cols):
        raw = raw_cols[c] if c < len(raw_cols) and isinstance(raw_cols[c], dict) else {}
        columns.append({
            "align": raw.get("align", "default"),
            "width": raw.get("width"),
        })
    cells = []
    for raw in data.get("cells") or []:
        if not isinstance(raw, dict):
            continue
        try:
            r = int(raw.get("row"))
            c = int(raw.get("col"))
        except (TypeError, ValueError):
            continue
        if r < 0 or c < 0 or r >= n_rows or c >= n_cols:
            continue
        rs = max(1, int(raw.get("row_span") or 1))
        cs = max(1, int(raw.get("col_span") or 1))
        kind = raw.get("kind") or "inline"
        if kind not in ("inline", "blocks", "raw"):
            kind = "inline"
        cell = {
            "row": r, "col": c,
            "row_span": rs, "col_span": cs,
            "kind": kind,
            "text": str(raw.get("text") or ""),
        }
        if kind == "blocks":
            blocks = raw.get("blocks")
            if isinstance(blocks, list):
                cell["blocks"] = [str(b) for b in blocks]
        if raw.get("raw") is not None:
            cell["raw"] = str(raw.get("raw"))
        cells.append(cell)
    if not cells:
        raise TableError(i18n.t("table.err.empty"))
    return {
        "format": fmt,
        "source": data.get("source") if isinstance(data.get("source"), dict) else {},
        "n_rows": n_rows,
        "n_cols": n_cols,
        "header_rows": header_rows,
        "caption": data.get("caption"),
        "columns": columns,
        "cells": cells,
        "issues": list(data.get("issues") or []),
    }


def _serialize_markdown(doc: dict) -> str:
    issues = []
    for cell in doc["cells"]:
        if cell.get("row_span", 1) > 1 or cell.get("col_span", 1) > 1:
            issues.append(_issue(
                "error", "span_unsupported",
                i18n.t("table.issue.md_no_span"),
                row=cell["row"], col=cell["col"],
            ))
        if cell.get("kind", "inline") != "inline":
            issues.append(_issue(
                "error", "blocks_unsupported",
                i18n.t("table.issue.md_no_blocks"),
                row=cell["row"], col=cell["col"],
            ))
    if doc.get("header_rows") != 1:
        issues.append(_issue("error", "header_required", i18n.t("table.issue.md_header_one")))
    if doc.get("caption"):
        issues.append(_issue("error", "caption_unsupported", i18n.t("table.issue.md_no_caption")))
    if issues:
        raise TableWriteError(i18n.t("table.err.md_cannot_represent"), issues)
    matrix = [["" for _ in range(doc["n_cols"])] for _ in range(doc["n_rows"])]
    for cell in doc["cells"]:
        matrix[cell["row"]][cell["col"]] = cell.get("text", "")

    def md_cell(value) -> str:
        text = str(value).replace("\r\n", "\n").replace("\r", "\n")
        return text.replace("|", "\\|").replace("\n", "<br>")

    escaped = [[md_cell(v) for v in row] for row in matrix]
    lines = ["| " + " | ".join(escaped[0]) + " |"]
    specs = []
    for col in doc["columns"]:
        a = col.get("align", "default")
        if a == "left":
            specs.append(":" + "-" * 3)
        elif a == "right":
            specs.append("-" * 3 + ":")
        elif a == "center":
            specs.append(":" + "-" * 3 + ":")
        else:
            specs.append("-" * 3)
    lines.append("| " + " | ".join(specs) + " |")
    for row in escaped[1:]:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines) + "\n"


def _grid_source_lines(cell: dict) -> list[str]:
    kind = cell.get("kind", "inline")
    if kind == "blocks":
        blocks = cell.get("blocks")
        if not isinstance(blocks, list) or not blocks:
            blocks = [cell.get("text", "")]
        lines: list[str] = []
        for block in blocks:
            if lines:
                lines.append("")
            lines.extend(_cell_lines(block))
        return lines or [""]
    if kind == "raw":
        return _cell_lines(cell.get("raw", cell.get("text", "")))
    text = str(cell.get("text", "")).replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    if len(lines) > 1:
        return ["| " + line if line else "|" for line in lines]
    return lines or [""]


def _serialize_rst_grid(doc: dict) -> str:
    n_rows, n_cols = doc["n_rows"], doc["n_cols"]
    occupancy: dict[tuple[int, int], dict] = {}
    for cell in doc["cells"]:
        r, c = cell["row"], cell["col"]
        rs, cs = cell.get("row_span", 1), cell.get("col_span", 1)
        for rr in range(r, min(n_rows, r + rs)):
            for cc in range(c, min(n_cols, c + cs)):
                if (rr, cc) in occupancy and occupancy[(rr, cc)] is not cell:
                    msg = i18n.t("table.err.span_overlap")
                    raise TableWriteError(
                        msg,
                        [_issue("error", "span_overlap", msg, row=r, col=c)],
                    )
                occupancy[(rr, cc)] = cell
    cells_by_anchor: dict[tuple[int, int], dict] = {}
    for cell in doc["cells"]:
        cells_by_anchor[(cell["row"], cell["col"])] = cell
    # Fill holes with empty cells so the grid remains rectangular.
    for r in range(n_rows):
        for c in range(n_cols):
            if (r, c) not in occupancy:
                cell = {
                    "row": r, "col": c, "row_span": 1, "col_span": 1,
                    "kind": "inline", "text": "",
                }
                occupancy[(r, c)] = cell
                cells_by_anchor[(r, c)] = cell
                doc["cells"].append(cell)

    encoded: dict[int, list[str]] = {}
    for cell in doc["cells"]:
        encoded[id(cell)] = _grid_source_lines(cell)

    widths = [3] * n_cols
    # Single-column cells determine their own column width.
    for cell in doc["cells"]:
        if cell.get("col_span", 1) == 1:
            c = cell["col"]
            for line in encoded[id(cell)]:
                widths[c] = max(widths[c], _display_width(line))
    # Grow the last spanned column enough for wide multi-column cells.
    for cell in sorted(doc["cells"], key=lambda x: (x.get("col_span", 1), x["row"], x["col"])):
        cs = cell.get("col_span", 1)
        if cs <= 1:
            continue
        c = cell["col"]
        need = max((_display_width(line) for line in encoded[id(cell)]), default=0)
        available = sum(widths[c:c + cs]) + 3 * cs - 3
        if need > available:
            widths[c + cs - 1] += need - available

    xs = [0]
    for w in widths:
        xs.append(xs[-1] + w + 2)

    def border(ch: str = "-") -> str:
        return "+" + "+".join(ch * (w + 2) for w in widths) + "+"

    row_heights = [1] * n_rows
    for cell in doc["cells"]:
        if cell.get("row_span", 1) == 1:
            r = cell["row"]
            row_heights[r] = max(row_heights[r], len(encoded[id(cell)]))
    # A row-spanning cell's lines are placed in its anchor row; grow that row
    # so the content is not clipped. Remaining spanned rows keep blank lines.
    for cell in doc["cells"]:
        if cell.get("row_span", 1) > 1:
            r = cell["row"]
            row_heights[r] = max(row_heights[r], len(encoded[id(cell)]))

    def cell_interior(cell: dict, line_index: int) -> str:
        lines = encoded[id(cell)]
        text = lines[line_index] if line_index < len(lines) else ""
        cs = cell["col_span"]
        text_width = sum(widths[cell["col"]:cell["col"] + cs]) + 3 * (cs - 1)
        return " " + _pad_display(text, text_width) + " "

    def content_line(r: int, line_index: int) -> str:
        parts = ["|"]
        c = 0
        while c < n_cols:
            cell = occupancy[(r, c)]
            anchor = (cell["row"], cell["col"])
            if anchor != (r, c) and cell["row"] == r:
                # Covered by a colspan starting earlier; should have been skipped.
                c += 1
                continue
            if cell["row"] == r:
                parts.append(cell_interior(cell, line_index))
            else:
                parts.append(cell_interior(cell, 10 ** 9))
            parts.append("|")
            c += max(1, cell.get("col_span", 1))
        return "".join(parts)

    def crosses_boundary(r: int, c: int) -> bool:
        if r + 1 >= n_rows:
            return False
        cell = occupancy.get((r + 1, c))
        return bool(cell and cell["row"] <= r < cell["row"] + cell.get("row_span", 1) - 1)

    def internal_span_boundary(r: int, j: int) -> bool:
        if r + 1 >= n_rows or j <= 0 or j >= n_cols:
            return False
        cell = occupancy.get((r + 1, j - 1))
        if not cell:
            return False
        return bool(
            cell["row"] <= r < cell["row"] + cell.get("row_span", 1) - 1
            and cell["col"] < j < cell["col"] + cell.get("col_span", 1)
        )

    def between_border(r: int, ch: str = "-") -> str | None:
        crossing = [crosses_boundary(r, c) for c in range(n_cols)]
        if not any(crossing):
            return border(ch)
        if all(crossing):
            # No new logical row starts here; a border line would be empty.
            return None
        chars = []
        for j in range(n_cols + 1):
            left_border = j > 0 and not crossing[j - 1]
            right_border = j < n_cols and not crossing[j]
            if left_border or right_border:
                chars.append("+")
            elif j == 0 or j == n_cols:
                chars.append("|")
            elif internal_span_boundary(r, j):
                chars.append(" ")
            else:
                chars.append("|")
        out = [chars[0]]
        for c in range(n_cols):
            if crossing[c]:
                out.append(" " * (widths[c] + 2))
            else:
                out.append(ch * (widths[c] + 2))
            out.append(chars[c + 1])
        return "".join(out)

    out: list[str] = [border()]
    for r in range(n_rows):
        for i in range(row_heights[r]):
            out.append(content_line(r, i))
        if r + 1 < n_rows:
            ch = "=" if r + 1 == doc.get("header_rows", 0) else "-"
            b = between_border(r, ch)
            if b:
                out.append(b)
    out.append(border())
    return "\n".join(out) + "\n"


def serialize_table_document(data: dict) -> dict:
    """Serialize a document table model into source text."""
    doc = _normalize_document(data)
    fmt = doc["format"]
    issues = list(doc.get("issues") or [])
    if fmt == "markdown":
        text = _serialize_markdown(doc)
        format_changed = False
    elif fmt in ("rst-grid", "rst-simple"):
        text = _serialize_rst_grid(doc)
        format_changed = fmt == "rst-simple"
    else:
        raise TableError(i18n.t("table.err.unsupported_fmt"))
    return {"text": text, "issues": issues, "format_changed": format_changed}


def serialize_table(data: dict) -> str:
    """Legacy serializer accepting the flat model or a TableDoc wrapper."""
    return serialize_table_document(data)["text"]
