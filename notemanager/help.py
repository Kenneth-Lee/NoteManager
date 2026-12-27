"""Build the packaged, read-only help project on demand (bilingual `zh` / `en`)."""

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
_BUILT_BY_LANG: dict[str, Path] = {}


def _norm_lang(lang: str | None) -> str:
    return "en" if str(lang or "").strip().lower().startswith("en") else "zh"


def help_root(lang: str = "zh") -> Path:
    norm = _norm_lang(lang)
    base = HOME_NM_DIR / "help"
    return base / "en" if norm == "en" else base


def help_source_dir(lang: str = "zh") -> Path:
    return help_root(lang) / "source"


def help_html_dir(lang: str = "zh") -> Path:
    return help_source_dir(lang) / ".NoteManager" / "html"


def _package_rst_dir(lang: str = "zh") -> Path:
    norm = _norm_lang(lang)
    if norm == "en":
        en_dir = _PACKAGE_HELP / "en"
        if en_dir.is_dir():
            return en_dir
    return _PACKAGE_HELP


def history_md() -> Path | None:
    """仓库根的 HISTORY.md（打包进 wheel 后是 help/HISTORY.md）。作为帮助页“版本历史”一起建：
    哪怕特性没发布 HISTORY 也在更新，看帮助里的日志就知道跑的是什么版本。"""
    for cand in (_PACKAGE_HELP.parent.parent / "HISTORY.md", _PACKAGE_HELP / "HISTORY.md"):
        if cand.is_file():
            return cand
    return None


def _help_signature(lang: str = "zh") -> str:
    norm = _norm_lang(lang)
    rst_dir = _package_rst_dir(norm)
    digest = hashlib.sha1()
    digest.update(f"lang:{norm}".encode("utf-8"))
    for src in sorted(rst_dir.glob("*.rst")):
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


def _format_english_history(raw: str) -> str:
    lines = raw.splitlines()
    if lines and lines[0].lstrip().startswith("# "):
        lines = lines[1:]
        while lines and not lines[0].strip():
            lines.pop(0)
    body = "\n".join(lines).rstrip() + "\n"
    header = (
        "# Version History\n\n"
        "> Note: Repository release notes (`HISTORY.md`) are maintained in Chinese.\n\n"
    )
    return header + body


def _copy_sources(source_dir: Path, lang: str = "zh") -> None:
    norm = _norm_lang(lang)
    rst_dir = _package_rst_dir(norm)
    source_dir.mkdir(parents=True, exist_ok=True)
    for old in source_dir.glob("*.rst"):
        old.unlink()
    for old in source_dir.glob("*.md"):
        old.unlink()
    for src in rst_dir.glob("*.rst"):
        shutil.copy2(src, source_dir / src.name)
    hist = history_md()
    if hist is not None:
        if norm == "en":
            raw_hist = hist.read_text(encoding="utf-8")
            (source_dir / "history.md").write_text(
                _format_english_history(raw_hist), encoding="utf-8"
            )
        else:
            shutil.copy2(hist, source_dir / "版本历史.md")
    # 帮助正文里用到的图片/标注等工程资源（例如 `_static/xxx.png`）；它们不在
    # `.rst` glob 里，但渲染整篇帮助时必须跟源文件一起复制。
    assets = _PACKAGE_HELP / "_static"
    if assets.is_dir():
        dst = source_dir / "_static"
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(assets, dst)


def ensure_help_html(lang: str = "zh") -> Path:
    """Build packaged help once per language & version and return its HTML dir."""
    global _BUILT
    norm = _norm_lang(lang)
    if _BUILT is None:
        _BUILT_BY_LANG.clear()
    cached = _BUILT_BY_LANG.get(norm)
    if cached is not None and (cached / "index.html").is_file():
        return cached
    with _LOCK:
        if _BUILT is None:
            _BUILT_BY_LANG.clear()
        cached = _BUILT_BY_LANG.get(norm)
        if cached is not None and (cached / "index.html").is_file():
            return cached
        root = help_root(norm)
        source_dir = help_source_dir(norm)
        html_dir = help_html_dir(norm)
        marker = root / "built.json"
        sig = _help_signature(norm)
        marker_ok = False
        if marker.is_file() and (html_dir / "index.html").is_file():
            try:
                data = json.loads(marker.read_text(encoding="utf-8"))
                marker_ok = (
                    data.get("version") == __version__
                    and data.get("signature") == sig
                    and data.get("lang", "zh") == norm
                )
            except (OSError, json.JSONDecodeError):
                marker_ok = False
        if not marker_ok:
            _copy_sources(source_dir, norm)
            from notemanager.builder import full_build
            # 帮助页直接烘烙 "help" 页型：只读 Profile + nm-help.js 都在
            # 模板里生成，不再做事后字符串补丁。
            full_build(source_dir, page_flavor="help", project_name="NoteManager WebUI")
            try:
                (html_dir / "home.html").unlink()
            except FileNotFoundError:
                pass
            except OSError:
                pass
            root.mkdir(parents=True, exist_ok=True)
            marker.write_text(
                json.dumps(
                    {"version": __version__, "lang": norm, "signature": sig},
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
        _BUILT_BY_LANG[norm] = html_dir
        _BUILT = html_dir
        return html_dir
