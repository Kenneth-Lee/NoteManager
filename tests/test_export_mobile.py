import json
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

from notemanager.export_bundle import export_mobile_html_zip


CHROMIUM = (
    shutil.which("chromium")
    or shutil.which("chromium-browser")
    or shutil.which("google-chrome")
)


def _make_export(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path / "proj"
    root.mkdir()
    (root / "a.rst").write_text(
        ":index:`ftrace`\n***************\n\nftrace is useful for tracing.\n",
        encoding="utf-8",
    )
    (root / "b.rst").write_text(
        "Second\n======\n\nAnother note.\n\nSee :ref:`ftrace`.\n",
        encoding="utf-8",
    )
    out = tmp_path / "out.html.zip"
    export_mobile_html_zip(root, out)
    site = tmp_path / "site"
    with zipfile.ZipFile(out) as zf:
        zf.extractall(site)
    return out, site


def test_export_tree_has_no_interactive_buttons_and_embeds_search(tmp_path):
    out, site = _make_export(tmp_path)
    with zipfile.ZipFile(out) as zf:
        names = set(zf.namelist())
        index = zf.read("index.html").decode("utf-8")
        search = zf.read("_static/export-search.js").decode("utf-8")
        note = zf.read("b.html").decode("utf-8")
    assert "nm-tree-open" not in index
    assert "nm-tree-add" not in index
    assert "nm-file-del" not in index
    assert "_static/export-search.js" in index
    assert "_index/search_index.json" not in names
    assert "NM_EXPORT_SEARCH_INDEX" in search
    assert "ftrace" in search
    assert 'href="a.html#ftrace">ftrace</a>' in note


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_export_search_works_from_file_url(tmp_path):
    _, site = _make_export(tmp_path)
    page = site / "index.html"
    html = page.read_text(encoding="utf-8")
    html = html.replace(
        "</body>",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var input = document.getElementById('nm-export-search-input');
    input.value = 'ftrace';
    input.dispatchEvent(new Event('input', {bubbles: true}));
    setTimeout(function () {
      document.title = JSON.stringify({
        hasIndex: !!window.NM_EXPORT_SEARCH_INDEX,
        results: document.querySelectorAll('.nm-exp-result-item').length
      });
    }, 1200);
  }, 500);
});
</script></body>""",
    )
    page.write_text(html, encoding="utf-8")
    result = subprocess.run(
        [
            CHROMIUM,
            "--headless=new",
            "--no-sandbox",
            "--disable-gpu",
            "--allow-file-access-from-files",
            "--window-size=1200,900",
            f"--user-data-dir={tmp_path / 'profile'}",
            "--virtual-time-budget=12000",
            "--dump-dom",
            page.as_uri(),
        ],
        capture_output=True,
        text=True,
        timeout=40,
    )
    match = re.search(r"<title>(.*?)</title>", result.stdout, re.S)
    assert match, result.stderr[-2000:]
    data = json.loads(match.group(1))
    assert data["hasIndex"] is True
    assert data["results"] > 0
