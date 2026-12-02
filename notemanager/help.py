"""Build the packaged, read-only help project on demand."""

from __future__ import annotations

import json
import shutil
import threading
from pathlib import Path

from notemanager import __version__

HOME_NM_DIR = Path.home() / ".NoteManager"
_PACKAGE_HELP = Path(__file__).with_name("help")
_LOCK = threading.Lock()
_BUILT: Path | None = None


def help_root() -> Path:
    return HOME_NM_DIR / "help"


def help_source_dir() -> Path:
    return help_root() / "source"


def help_html_dir() -> Path:
    return help_source_dir() / ".NoteManager" / "html"


def _copy_sources(source_dir: Path) -> None:
    source_dir.mkdir(parents=True, exist_ok=True)
    for old in source_dir.glob("*.rst"):
        old.unlink()
    for src in _PACKAGE_HELP.glob("*.rst"):
        shutil.copy2(src, source_dir / src.name)


def _inject_help_script(html_dir: Path) -> None:
    for page in html_dir.rglob("*.html"):
        try:
            text = page.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if "nm-help.js" in text:
            continue
        depth = len(page.relative_to(html_dir).parts) - 1
        prefix = "../" * depth
        tag = f'<script src="{prefix}_static/nm-help.js"></script>\n'
        text = text.replace("</body>", tag + "</body>", 1)
        # Help is generated from packaged sources and must remain read-only.
        text = text.replace('"editable": true', '"editable": false')
        text = text.replace('data-nm-source-editable="true"', 'data-nm-source-editable="false"')
        try:
            page.write_text(text, encoding="utf-8")
        except OSError:
            continue


def ensure_help_html() -> Path:
    """Build packaged help once per application version and return its HTML dir."""
    global _BUILT
    if _BUILT is not None and (_BUILT / "index.html").is_file():
        return _BUILT
    with _LOCK:
        if _BUILT is not None and (_BUILT / "index.html").is_file():
            return _BUILT
        root = help_root()
        source_dir = help_source_dir()
        html_dir = help_html_dir()
        marker = root / "built.json"
        marker_ok = False
        if marker.is_file() and (html_dir / "index.html").is_file():
            try:
                data = json.loads(marker.read_text(encoding="utf-8"))
                marker_ok = data.get("version") == __version__
            except (OSError, json.JSONDecodeError):
                marker_ok = False
        if not marker_ok:
            _copy_sources(source_dir)
            from notemanager.builder import full_build
            full_build(source_dir)
            # ``full_build`` emits a project landing page at index.html.  The
            # help home is home.html, so make that the help index.
            home = html_dir / "home.html"
            if home.is_file():
                shutil.copy2(home, html_dir / "index.html")
            _inject_help_script(html_dir)
            root.mkdir(parents=True, exist_ok=True)
            marker.write_text(
                json.dumps({"version": __version__}, ensure_ascii=False),
                encoding="utf-8",
            )
        _BUILT = html_dir
        return html_dir
