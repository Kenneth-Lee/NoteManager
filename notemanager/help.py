"""Build the packaged, read-only help project on demand."""

from __future__ import annotations

import hashlib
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


def _help_signature() -> str:
    digest = hashlib.sha1()
    for src in sorted(_PACKAGE_HELP.glob("*.rst")):
        digest.update(src.name.encode("utf-8"))
        digest.update(src.read_bytes())
    # 帮助页由这些源烘烙：改动任意一个都应触发重建。
    for f in (
        _PACKAGE_HELP.parent / "renderer" / "assets" / "nm-help.js",
        _PACKAGE_HELP.parent / "renderer" / "assets" / "nm-source-view.js",
        _PACKAGE_HELP.parent / "renderer" / "template.py",
        _PACKAGE_HELP.parent / "builder.py",
    ):
        if f.is_file():
            digest.update(f.read_bytes())
    return digest.hexdigest()


def _copy_sources(source_dir: Path) -> None:
    source_dir.mkdir(parents=True, exist_ok=True)
    for old in source_dir.glob("*.rst"):
        old.unlink()
    for src in _PACKAGE_HELP.glob("*.rst"):
        shutil.copy2(src, source_dir / src.name)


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
                marker_ok = (data.get("version") == __version__ and
                             data.get("signature") == _help_signature())
            except (OSError, json.JSONDecodeError):
                marker_ok = False
        if not marker_ok:
            _copy_sources(source_dir)
            from notemanager.builder import full_build
            # 帮助页直接烘烙 "help" 页型：只读 Profile + nm-help.js 都在
            # 模板里生成，不再做事后字符串补丁。
            full_build(source_dir, page_flavor="help")
            # ``full_build`` emits a project landing page at index.html.  The
            # help home is home.html, so make that the help index.
            home = html_dir / "home.html"
            if home.is_file():
                shutil.copy2(home, html_dir / "index.html")
            root.mkdir(parents=True, exist_ok=True)
            marker.write_text(
                json.dumps(
                    {"version": __version__, "signature": _help_signature()},
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
        _BUILT = html_dir
        return html_dir
