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


def history_md() -> Path | None:
    """仓库根的 HISTORY.md（打包进 wheel 后是 help/HISTORY.md）。作为帮助页“版本历史”一起建：
    哪怕特性没发布 HISTORY 也在更新，看帮助里的日志就知道跑的是什么版本。"""
    for cand in (_PACKAGE_HELP.parent.parent / "HISTORY.md", _PACKAGE_HELP / "HISTORY.md"):
        if cand.is_file():
            return cand
    return None


def _help_signature() -> str:
    digest = hashlib.sha1()
    for src in sorted(_PACKAGE_HELP.glob("*.rst")):
        digest.update(src.name.encode("utf-8"))
        digest.update(src.read_bytes())
    hist = history_md()
    if hist is not None:
        digest.update(b"HISTORY.md")
        digest.update(hist.read_bytes())
    # 帮助页由这些源烘烙：改动任意一个都应触发重建。
    assets = _PACKAGE_HELP / "_static"
    if assets.is_dir():
        for f in sorted(assets.rglob("*")):
            if f.is_file():
                digest.update(f.relative_to(_PACKAGE_HELP).as_posix().encode("utf-8"))
                digest.update(f.read_bytes())
    for f in (
        _PACKAGE_HELP.parent / "renderer" / "assets" / "nm-i18n.js",
        _PACKAGE_HELP.parent / "renderer" / "assets" / "nm-help.js",
        _PACKAGE_HELP.parent / "renderer" / "assets" / "nm-annotations.js",
        _PACKAGE_HELP.parent / "renderer" / "assets" / "nm-icons.js",
        _PACKAGE_HELP.parent / "renderer" / "assets" / "nm-command-core.js",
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
    for old in source_dir.glob("*.md"):
        old.unlink()
    for src in _PACKAGE_HELP.glob("*.rst"):
        shutil.copy2(src, source_dir / src.name)
    hist = history_md()
    if hist is not None:
        shutil.copy2(hist, source_dir / "版本历史.md")
    # 帮助正文里用到的图片/标注等工程资源（例如 `_static/xxx.png`）；它们不在
    # `.rst` glob 里，但渲染整篇帮助时必须跟源文件一起复制。
    assets = _PACKAGE_HELP / "_static"
    if assets.is_dir():
        dst = source_dir / "_static"
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(assets, dst)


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
            full_build(source_dir, page_flavor="help", project_name="NoteManager WebUI")
            # 根目录的 index.rst 就是帮助首页，由 full_build 的 landing page
            # 直接嵌入 index.html；不再需要把 home.html 复制成首页。旧版本留下的
            # home.html 要清掉，否则它会作为一个过期的帮助页继续存在。
            try:
                (html_dir / "home.html").unlink()
            except FileNotFoundError:
                pass
            except OSError:
                pass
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
