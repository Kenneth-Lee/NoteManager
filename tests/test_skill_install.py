"""随包 Agent Skill（refer-to-code + nmr）：安装/卸载，以及 SKILL.md 与 CLI 的漂移检查。"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

import notemanager.skill_install as S
from notemanager.cli import build_parser

SKILL_MD = S.bundled_skill_dir() / "SKILL.md"
REF_MD = S.bundled_skill_dir("refer-to-code") / "SKILL.md"


def test_skills_ship_with_package():
    for md, name in ((SKILL_MD, "nmr"), (REF_MD, "refer-to-code")):
        assert md.is_file()
        text = md.read_text(encoding="utf-8")
        assert text.startswith("---\n") and f"name: {name}" in text.split("---")[1]
        assert "description:" in text.split("---")[1]
    assert S.bundled_skill_names() == ["refer-to-code", "nmr"]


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


def test_cli_commands_exist_in_both_skills():
    """SKILL.md 代码块里出现的每个 nmr 子命令和选项都必须真的存在，防止文档和代码各走各的。"""
    commands = _cli_commands()
    seen = set()
    for md in (SKILL_MD, REF_MD):
        text = md.read_text(encoding="utf-8")
        for block in re.findall(r"```.*?```", text, flags=re.S):
            for line in block.splitlines():
                m = re.match(r"\s*nmr\s+(\S+)(.*)", line)
                if not m:
                    continue
                cmd, rest = m.group(1), m.group(2)
                assert cmd in commands, f"{md.parent.name} 写了不存在的命令: nmr {cmd}"
                seen.add(cmd)
                for flag in re.findall(r"(?<![\w-])(--?[a-zA-Z][\w-]*)", rest):
                    assert flag in _flags(cmd), f"{md.parent.name} 写了不存在的选项: nmr {cmd} {flag}"
    assert {"view", "check", "diag", "search", "status", "start", "rebuild"} <= seen


def test_skill_contents():
    """nmr：自检 + 评审清单（复用 refer-to-code 格式，再 nmr diag）；refer-to-code：通用位置清单。"""
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "nmr check" in text and "--stdin --format mermaid" in text
    assert "refer-to-code" in text and "| 该行原文" in text and "nmr diag LOC-" in text
    assert "nmr-check-markup" not in text.split("---", 2)[1]
    assert set(S.LEGACY_SKILLS) == {"nmr-check-markup"}
    ref = REF_MD.read_text(encoding="utf-8")
    head = ref.split("---")[1]
    assert "校对清单" in head and "调用链" in head          # 两个目标场景都在触发描述里
    assert "| 该行原文" in ref and ":cfile" in ref and "nmr diag" in ref


def test_install_and_uninstall_user_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "HOME_NM_DIR", tmp_path / ".NoteManager")
    monkeypatch.setattr(S.Path, "home", lambda: tmp_path)  # type: ignore[attr-defined]
    root = S.skills_root()
    assert root == tmp_path / ".agents" / "skills"
    info = S.install(root)
    assert set(info["installed"]) == {"refer-to-code", "nmr"}
    assert info["installed"]["nmr"]["replaced"] is False
    assert (root / "nmr" / "SKILL.md").read_text(encoding="utf-8") == SKILL_MD.read_text(encoding="utf-8")
    assert S.is_ours(root / "refer-to-code", "refer-to-code")
    # 重复安装 = 更新，不报错
    assert S.install(root)["installed"]["nmr"]["replaced"] is True
    st = S.status()
    assert st["installed"] == {str(root / "refer-to-code"): True, str(root / "nmr"): True}
    # 别人的目录不覆盖、不删除
    other = tmp_path / "elsewhere" / "nmr"
    other.mkdir(parents=True)
    (other / "SKILL.md").write_text("# not ours\n")
    with pytest.raises(S.SkillInstallError):
        S.install_one(other, "nmr")
    (root / "nmr" / "SKILL.md").write_text("---\nname: someone-else\n---\n")
    info = S.uninstall(root)
    assert info["removed"] == [str(root / "refer-to-code")] and (root / "nmr").exists()
    (root / "nmr" / "SKILL.md").write_text(SKILL_MD.read_text(encoding="utf-8"))
    S.install(root)
    S.uninstall(root)
    assert not (root / "nmr").exists() and not (root / "refer-to-code").exists()
    assert S.status()["installed"] == {}


def test_old_refer_to_code_is_upgraded_not_refused(tmp_path, monkeypatch):
    """用户机器上原有的 refer-to-code（frontmatter name 相同）视为旧版：覆盖升级，不报错。"""
    monkeypatch.setattr(S, "HOME_NM_DIR", tmp_path / ".NoteManager")
    root = tmp_path / "skills"
    (root / "refer-to-code").mkdir(parents=True)
    (root / "refer-to-code" / "SKILL.md").write_text("---\nname: refer-to-code\ndescription: 旧版\n---\n旧内容\n")
    info = S.install(root)
    assert info["installed"]["refer-to-code"]["replaced"] is True
    assert "| 该行原文" in (root / "refer-to-code" / "SKILL.md").read_text(encoding="utf-8")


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
    assert len(hints) == 1 and "nmr-check-markup" in hints[0]   # refer-to-code 是随包 skill，不提示
