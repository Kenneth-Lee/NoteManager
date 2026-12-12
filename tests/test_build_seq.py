"""构建序号（builder.py 文件头“构建序号”）：每次构建单调加一，写进 status.json，并烙在本轮
产出的页面 Profile 里。浏览器拿两个号比大小决定要不要整页刷新（tests/test_reload_rules.py）。"""

from __future__ import annotations

import json
import re
from pathlib import Path

from notemanager.builder import (
    _page_build_seq,
    full_build,
    rebuild_globals_only,
    remove_file,
    update_file,
    update_pages,
)
from notemanager.renderer.template import wrap_html


def _status(root: Path) -> dict:
    return json.loads((root / ".NoteManager" / "status.json").read_text(encoding="utf-8"))


def _page_seq(path: Path) -> int:
    html = path.read_text(encoding="utf-8")
    m = re.search(r'id="nm-page-meta">(.*?)</script>', html, re.S)
    assert m, path
    return int(json.loads(m.group(1)).get("build_seq") or 0)


def test_build_seq_is_monotonic_and_stamped_on_pages(tmp_path: Path):
    (tmp_path / "a.rst").write_text("a\n=====\n\n正文\n", encoding="utf-8")
    (tmp_path / "b.rst").write_text("b\n=====\n\n正文\n", encoding="utf-8")
    html = tmp_path / ".NoteManager" / "html"

    full_build(tmp_path)
    assert _status(tmp_path)["build_seq"] == 1
    assert _page_seq(html / "a.html") == 1
    assert _page_seq(html / "b.html") == 1
    assert _page_seq(html / "index.html") == 1
    assert _page_build_seq() == 0, "构建结束后线程局部序号要清掉"

    # 单文件更新：被更新的页面与 status 同号，没碰的页面保留旧号
    update_file(tmp_path, tmp_path / "b.rst", refresh_static_assets=False)
    assert _status(tmp_path)["build_seq"] == 2
    assert _page_seq(html / "b.html") == 2
    assert _page_seq(html / "a.html") == 1
    assert _page_build_seq() == 0

    remove_file(tmp_path, tmp_path / "a.rst")
    assert _status(tmp_path)["build_seq"] == 3
    assert _page_build_seq() == 0


def test_update_pages_defers_globals_but_keeps_one_seq(tmp_path: Path):
    """编辑器保存的页面阶段不写 status；后台全局阶段补写时沿用同一个序号。

    页面阶段拿 status 的号 +1，但 status 还没写；后台 rebuild_globals_only 再读 status
    时仍拿到同一个号，页面与 status 最终同号，浏览器不会因为“工程比页面新”多刷一次。
    """
    (tmp_path / "a.rst").write_text("a\n=====\n\n旧正文\n", encoding="utf-8")
    html = tmp_path / ".NoteManager" / "html"
    full_build(tmp_path)
    before = _status(tmp_path)["build_seq"]

    result = update_pages(tmp_path, tmp_path / "a.rst", refresh_static_assets=False)
    assert result["globals_pending"] is True
    assert _page_seq(html / "a.html") == before + 1
    assert _status(tmp_path)["build_seq"] == before, "页面阶段不应写 status"

    rebuild_globals_only(
        tmp_path, refresh_static_assets=False, refresh_project_assets=False,
    )
    assert _status(tmp_path)["build_seq"] == before + 1
    assert _page_seq(html / "a.html") == before + 1
    assert _page_build_seq() == 0


def test_build_seq_survives_missing_or_corrupt_status(tmp_path: Path):
    (tmp_path / "a.rst").write_text("a\n=====\n\n正文\n", encoding="utf-8")
    full_build(tmp_path)
    full_build(tmp_path)
    assert _status(tmp_path)["build_seq"] == 2
    (tmp_path / ".NoteManager" / "status.json").write_text("{not json", encoding="utf-8")
    full_build(tmp_path)
    assert _status(tmp_path)["build_seq"] == 1, "status 坏了从 1 重新计数，不抛异常"
    (tmp_path / ".NoteManager" / "status.json").unlink()
    full_build(tmp_path)
    assert _status(tmp_path)["build_seq"] == 1


def test_update_file_early_return_leaves_status_alone(tmp_path: Path):
    (tmp_path / "a.rst").write_text("a\n=====\n\n正文\n", encoding="utf-8")
    full_build(tmp_path)
    before = _status(tmp_path)
    pic = tmp_path / "x.png"
    pic.write_bytes(b"\x89PNG")
    update_file(tmp_path, pic)          # 非文档：直接返回，不该动 status
    assert _status(tmp_path) == before
    assert _page_build_seq() == 0


def test_wrap_html_records_build_seq_in_profile():
    html = wrap_html("<p>x</p>", "t", "d/a.html", build_seq=7)
    m = re.search(r'id="nm-page-meta">(.*?)</script>', html, re.S)
    assert json.loads(m.group(1))["build_seq"] == 7
    html = wrap_html("<p>x</p>", "t", "d/a.html")
    assert json.loads(re.search(r'id="nm-page-meta">(.*?)</script>', html, re.S).group(1))["build_seq"] == 0
