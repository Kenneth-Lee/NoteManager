from __future__ import annotations

import posixpath
import re
import zipfile
from pathlib import Path
from urllib.parse import unquote, urlparse

from notemanager.export_bundle import export_mobile_html_zip
from notemanager.ref_resolver import resolve_references


def _project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    (root / "source" / "ext").mkdir(parents=True)
    (root / "source" / "sub").mkdir(parents=True)
    (root / "source" / "01.rst").write_text(
        "首页\n====\n\n"
        ":doc:`ext/x`\n\n"
        ".. toctree::\n\n   ext/x\n",
        encoding="utf-8",
    )
    (root / "source" / "ext" / "x.rst").write_text(
        "X\n=\n\nbody\n", encoding="utf-8"
    )
    (root / "source" / "sub" / "y.rst").write_text(
        "Y\n=\n\n:doc:`../ext/x`\n", encoding="utf-8"
    )
    return root


def test_doc_role_is_relative_to_current_page():
    html = '<a href="#doc-ext/x">x</a>'
    out = resolve_references(html, "source/01.html", {}, {}, {})
    assert 'href="ext/x.html"' in out, out
    out = resolve_references(
        '<a href="#doc-/ext/x">x</a>', "source/sub/y.html", {}, {}, {}
    )
    assert 'href="../../ext/x.html"' in out, out


def test_exported_nested_doc_links_resolve(tmp_path: Path):
    root = _project(tmp_path)
    zpath = tmp_path / "proj.html.zip"
    export_mobile_html_zip(root, zpath)
    with zipfile.ZipFile(zpath) as zf:
        names = set(zf.namelist())
        page = zf.read("source/01.html").decode("utf-8")
        assert 'href="ext/x.html"' in page, page
        y = zf.read("source/sub/y.html").decode("utf-8")
        assert 'href="../ext/x.html"' in y, y
        # 所有本地链接都能在 zip 内按当前页面目录解析到真实文件。
        bad = []
        for name in names:
            if not name.endswith(".html"):
                continue
            text = zf.read(name).decode("utf-8", errors="replace")
            for match in re.finditer(r'<a\b[^>]*\bhref="([^"]*)"', text, re.I):
                raw = match.group(1).replace("&amp;", "&")
                parsed = urlparse(raw)
                if parsed.scheme or parsed.netloc or raw.startswith(
                    ("#", "mailto:", "javascript:", "data:")
                ):
                    continue
                target = unquote(parsed.path or "")
                if not target:
                    continue
                if target.startswith("/"):
                    resolved = target.lstrip("/")
                else:
                    resolved = posixpath.normpath(
                        posixpath.join(posixpath.dirname(name), target)
                    )
                if resolved.startswith("../") or resolved not in names:
                    bad.append((name, raw, resolved))
        assert not bad, bad
