"""nmr skill：随包 Agent Skill 的安装/卸载，以及 SKILL.md 与 CLI 的漂移检查。"""
from __future__ import annotations

import re
from pathlib import Path

import notemanager.skill_install as S
from notemanager.cli import build_parser

SKILL_MD = S.bundled_skill_dir() / "SKILL.md"


def test_skill_md_ships_with_package():
    assert SKILL_MD.is_file()
    text = SKILL_MD.read_text(encoding="utf-8")
    assert text.startswith("---\n") and "name: nmr" in text
    assert "description:" in text.split("---")[1]


def _cli_commands() -> set[str]:
    parser = build_parser()
    sub = next(a for a in parser._actions if hasattr(a, "choices") and isinstance(a.choices, dict))
    return set(sub.choices)


def _flags(command: str) -> set[str]:
    parser = build_parser()
    sub = next(a for a in parser._actions if hasattr(a, "choices") and isinstance(a.choices, dict))
    p = sub.choices[command]
    names = set()
    for a in p._actions:
        names.update(a.option_strings)
    if getattr(p, "_subparsers", None) is not None:
        for sp in getattr(p, "_subparsers").choices.values():
            for a in sp._actions:
                names.update(a.option_strings)
    return names


def test_skill_md_commands_exist_in_cli():
    """SKILL.md 代码块里出现的每个 nmr 子命令和选项都必须真的存在，防止文档和代码各走各的。"""
    text = SKILL_MD.read_text(encoding="utf-8")
    commands = _cli_commands()
    seen = set()
    for block in re.findall(r"```.*?```", text, flags=re.S):
        for line in block.splitlines():
            m = re.match(r"\s*nmr\s+(\S+)(.*)", line)
            if not m:
                continue
            cmd, rest = m.group(1), m.group(2)
            if not cmd.isalpha():
                continue
            assert cmd in commands, f"SKILL.md 写了不存在的命令: nmr {cmd}"
            seen.add(cmd)
            for flag in re.findall(r"(?<![\w-])(--?[a-zA-Z][\w-]*)", rest):
                if flag in {"--"}:
                    continue
                assert flag in _flags(cmd), f"SKILL.md 写了不存在的选项: nmr {cmd} {flag}"
    assert {"view", "check", "diag", "search", "status", "start", "rebuild"} <= seen


def test_install_and_uninstall_user_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "HOME_NM_DIR", tmp_path / ".NoteManager")
    monkeypatch.setattr(S.Path, "home", lambda: tmp_path)  # type: ignore[attr-defined]
    target = S.user_target_dir()
    assert target == tmp_path / ".agents" / "skills" / "nmr"
    info = S.install(target)
    assert info["replaced"] is False
    assert (target / "SKILL.md").read_text(encoding="utf-8") == SKILL_MD.read_text(encoding="utf-8")
    # 重复安装 = 更新，不报错
    assert S.install(target)["replaced"] is True
    st = S.status()
    assert st["installed"] == {str(target): True}
    # 别人的目录不覆盖、不删除
    other = tmp_path / "elsewhere" / "nmr"
    other.mkdir(parents=True)
    (other / "SKILL.md").write_text("# not ours\n")
    import pytest
    with pytest.raises(S.SkillInstallError):
        S.install(other)
    (target / "SKILL.md").write_text("---\nname: someone-else\n---\n")
    info = S.uninstall(None)
    assert info["removed"] == [] and target.exists()
    (target / "SKILL.md").write_text(SKILL_MD.read_text(encoding="utf-8"))
    assert S.uninstall(target)["removed"] == [str(target)]
    assert not target.exists()
    assert S.status()["installed"] == {}


def test_project_target_uses_git_root(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / "a" / "b").mkdir(parents=True)
    assert S.project_target_dir(repo / "a" / "b") == repo / ".agents" / "skills" / "nmr"
    plain = tmp_path / "plain"
    plain.mkdir()
    assert S.project_target_dir(plain) == plain / ".agents" / "skills" / "nmr"


def test_legacy_skill_hint(tmp_path):
    root = tmp_path / "skills"
    (root / "nmr-check-markup").mkdir(parents=True)
    (root / "nmr-check-markup" / "SKILL.md").write_text("---\nname: nmr-check-markup\n---\n")
    (root / "refer-to-code").mkdir()
    (root / "refer-to-code" / "SKILL.md").write_text("---\nname: refer-to-code\n---\n")
    hints = S.legacy_hints(root)
    assert len(hints) == 1 and "nmr-check-markup" in hints[0]   # refer-to-code 是伙伴，不提示删
    assert S.legacy_hints(tmp_path / "none") == []


def test_skill_md_covers_check_and_quickfix_sections():
    text = SKILL_MD.read_text(encoding="utf-8")
    # 并入旧 skill 的两块内容必须都在
    assert "nmr check" in text and "--stdin --format mermaid" in text
    assert "LOC-" in text and ":行号:列号: 级别: 说明" in text and "nmr diag LOC-" in text
    # 格式以 refer-to-code 为准，nmr 引用它而不是取代它
    assert "以 refer-to-code" in text and "取代 refer-to-code" not in text
    assert "nmr-check-markup" not in text.split("---", 2)[1]
    assert "nmr-check-markup" in S.LEGACY_SKILLS and "refer-to-code" not in S.LEGACY_SKILLS
