"""HTML output path rules shared by building, references and indexing.

The project landing page owns ``index.html``.  A root ``index.rst``/``index.md``
is a normal note and therefore gets ``index-note.html``; otherwise writing the
note and generating the landing page would overwrite each other.  Directory
index notes (``sub/index.html``) do not collide and keep their usual path.
"""

from pathlib import Path

ROOT_INDEX_NOTE = "index-note.html"


def page_rel_path(rel_path: str | Path) -> Path:
    rel = Path(rel_path)
    html = rel.with_suffix(".html")
    if html == Path("index.html"):
        return Path(ROOT_INDEX_NOTE)
    return html
