"""`.nmrignore` 的目录规则：命中一个目录，等于命中它下面的所有内容（gitignore 语义）。

以前只拿文件自己的相对路径去匹配规则：写 `build/` 能用，写 `build` 或 `_*` 就只忽略根目录下
同名的那一层，子目录里的 build/、_static/ 全被扫描进来。
"""

from __future__ import annotations

from pathlib import Path

from notemanager.scanner import is_ignored_path, load_ignore_rules, scan_directory


def _project(tmp_path: Path, rules: str) -> Path:
    root = tmp_path / "proj"
    root.mkdir()
    for d in ("build", "sub/build", "_static", "sub/_static", "normal"):
        (root / d).mkdir(parents=True)
        (root / d / "x.rst").write_text("X\n=\n\n内容\n", encoding="utf-8")
    (root / ".nmrignore").write_text(rules, encoding="utf-8")
    return root


def test_plain_name_rule_ignores_directory_at_any_depth(tmp_path):
    root = _project(tmp_path, "build\n")
    files = [f.rel_path.as_posix() for f in scan_directory(root)]
    assert "build/x.rst" not in files
    assert "sub/build/x.rst" not in files
    assert "normal/x.rst" in files


def test_wildcard_rule_ignores_matching_directories(tmp_path):
    root = _project(tmp_path, "build\n_*\n")
    files = [f.rel_path.as_posix() for f in scan_directory(root)]
    assert files == ["normal/x.rst"], files


def test_dir_rule_and_negation_still_work(tmp_path):
    root = _project(tmp_path, "build/\n")
    rules = load_ignore_rules(root)
    assert is_ignored_path(root, root / "build" / "x.rst", rules=rules)
    assert is_ignored_path(root, root / "sub" / "build" / "x.rst", rules=rules)

    # 取反：只放行根目录下的 build
    (root / ".nmrignore").write_text("build/\n!/build\n", encoding="utf-8")
    rules = load_ignore_rules(root)
    assert not is_ignored_path(root, root / "build" / "x.rst", rules=rules)
    assert is_ignored_path(root, root / "sub" / "build" / "x.rst", rules=rules)


def test_anchored_rule_stays_at_root(tmp_path):
    root = _project(tmp_path, "/normal\n")
    files = [f.rel_path.as_posix() for f in scan_directory(root)]
    assert "normal/x.rst" not in files
    assert "build/x.rst" in files
