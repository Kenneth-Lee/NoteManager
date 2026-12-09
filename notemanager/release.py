"""当前版本的信息：版本号、发布日期、本次更新的条目——控制面板首页显示（docs/... 见 HISTORY.md）。
HISTORY.md 的格式：``## 0.7.5（2026-12-8）`` 后面是 bullet 列表。源码树里文件在仓库根，
安装后的包里若带了 notemanager/HISTORY.md 也能找到；都没有时只显示版本号。"""
from __future__ import annotations

import re
from pathlib import Path

from notemanager import __version__


def _history_path() -> Path | None:
    pkg = Path(__file__).resolve().parent
    for cand in (pkg / "HISTORY.md", pkg.parent / "HISTORY.md"):
        if cand.is_file():
            return cand
    return None


_HEAD_RE = re.compile(r"^##\s*(\S+?)\s*[（(]\s*([0-9]{4}-[0-9]{1,2}-[0-9]{1,2})")


def release_info(version: str | None = None) -> dict:
    """返回 {version, date, notes}：notes 是当前版本在 HISTORY.md 里的条目（去掉“- ”）。"""
    version = version or __version__
    info: dict = {"version": version, "date": "", "notes": []}
    path = _history_path()
    if path is None:
        return info
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return info
    lines = text.split("\n")
    i = 0
    while i < len(lines):
        m = _HEAD_RE.match(lines[i])
        if m and m.group(1) == version:
            info["date"] = m.group(2)
            i += 1
            buf: list[str] = []
            while i < len(lines) and not lines[i].startswith("## "):
                cur = lines[i]
                if cur.startswith("- "):
                    buf.append(cur[2:].strip())
                elif cur.startswith("  ") and buf:
                    buf[-1] += " " + cur.strip()
                i += 1
            info["notes"] = [b for b in buf if b]
            return info
        i += 1
    return info
