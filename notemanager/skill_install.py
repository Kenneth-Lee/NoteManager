"""把随包的 Agent Skill 装到 Agent Skills 目录。

随包两个 skill（纯说明，不含代码）：``refer-to-code`` 定义通用的位置清单格式（vim quickfix
+ 行文本锚点），``nmr`` 引用它并教 AI 用 nmr 展示笔记、自检渲染、``nmr diag`` 打开清单。
``nmr skill install`` 把它们复制到 ``~/.agents/skills/<name>/``（``--project`` 则是
``<当前仓库>/.agents/skills/<name>/``），并在 ``~/.NoteManager/skill/install.json`` 记下去向；
``nmr skill uninstall`` 按记录删。``.agents/skills`` 是 Agent Skills 的通用位置（pi、
Claude Code、Codex 等都认），但不同 agent 可能要求别处，命令结束时给出提示，由用户自己处理。

不绑定任何具体 agent，也不在 import 时碰系统。
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

from .config_store import write_text_atomic
from . import i18n

HOME_NM_DIR = Path.home() / ".NoteManager"
# 随包的 skill，按安装顺序：refer-to-code 定义通用的位置清单格式，nmr 引用它并加 nmr diag 一步
SKILLS = ("refer-to-code", "nmr")
SKILL_NAME = "nmr"   # 兼容：主 skill 名


def bundled_skill_dir(name: str = SKILL_NAME) -> Path:
    return Path(__file__).resolve().parent / "skills" / name


def bundled_skill_names() -> list[str]:
    root = Path(__file__).resolve().parent / "skills"
    return [n for n in SKILLS if (root / n / "SKILL.md").is_file()]


def _state_path() -> Path:
    return HOME_NM_DIR / "skill" / "install.json"


def _load_state() -> dict:
    path = _state_path()
    if not path.is_file():
        return {"skills": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"skills": {}}
    if not isinstance(data, dict) or not isinstance(data.get("skills"), dict):
        return {"skills": {}}
    return data


def _save_state(state: dict) -> None:
    path = _state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(path, json.dumps(state, ensure_ascii=False, indent=2) + "\n")


def skills_root(project: bool = False, cwd: Path | None = None) -> Path:
    """skill 根目录：~/.agents/skills，或当前仓库/当前目录的 .agents/skills。"""
    if not project:
        return Path.home() / ".agents" / "skills"
    cur = (cwd or Path.cwd()).resolve()
    for cand in [cur, *cur.parents]:
        if (cand / ".git").exists():
            return cand / ".agents" / "skills"
    return cur / ".agents" / "skills"


def user_target_dir(name: str = SKILL_NAME) -> Path:
    return skills_root() / name


def project_target_dir(cwd: Path | None = None, name: str = SKILL_NAME) -> Path:
    return skills_root(project=True, cwd=cwd) / name


def is_ours(skill_dir: Path, name: str | None = None) -> bool:
    """目录里的 SKILL.md 是不是我们的（frontmatter name: <skill 名>），避免删别人的东西。"""
    md = skill_dir / "SKILL.md"
    if not md.is_file():
        return False
    want = name or skill_dir.name
    try:
        head = md.read_text(encoding="utf-8", errors="replace")[:600]
    except OSError:
        return False
    return head.startswith("---") and f"name: {want}" in head


def install_one(target: Path, name: str, *, dry_run: bool = False) -> dict:
    src = bundled_skill_dir(name)
    if not (src / "SKILL.md").is_file():
        raise SkillInstallError(i18n.t("skill.err.missing_bundled", src=src))
    existed = target.exists()
    if existed and not is_ours(target, name) and not dry_run:
        raise SkillInstallError(
            i18n.t("skill.err.foreign_exists", target=target, name=name)
        )
    if dry_run:
        print(i18n.t("skill.dry_run.copy", src=src, target=target))
        return {"path": str(target), "dry_run": True}
    if target.exists():
        shutil.rmtree(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, target)
    return {"path": str(target), "replaced": existed}


def install(root: Path, *, names: list[str] | None = None, dry_run: bool = False) -> dict:
    """把随包 skill 装到 root/<name>/。返回 {"installed": {name: info}}。"""
    result: dict = {"installed": {}}
    state = _load_state()
    for name in (names or bundled_skill_names()):
        target = root / name
        info = install_one(target, name, dry_run=dry_run)
        if not dry_run:
            state["skills"][str(target)] = {"name": name, "installed_at": _now()}
        result["installed"][name] = info
    if not dry_run:
        _save_state(state)
    return result


def uninstall(root: Path | None = None, *, dry_run: bool = False) -> dict:
    """按记录删除；给了 root 只删该根目录下的。只删 SKILL.md 是我们的目录。"""
    state = _load_state()
    recorded = state.get("skills", {})
    removed: list[str] = []
    for p in list(recorded):
        t = Path(p)
        if root is not None and t.parent != root:
            continue
        if not t.exists():
            recorded.pop(p, None)
            continue
        if not is_ours(t, recorded[p].get("name") if isinstance(recorded[p], dict) else None):
            print(i18n.t("skill.skip_foreign", target=t), file=sys.stderr)
            recorded.pop(p, None)
            continue
        if dry_run:
            print(i18n.t("skill.dry_run.remove", target=t))
        else:
            shutil.rmtree(t)
            removed.append(str(t))
        recorded.pop(p, None)
    if not dry_run:
        _save_state(state)
    return {"removed": removed}


def status() -> dict:
    state = _load_state()
    return {
        "bundled": {n: str(bundled_skill_dir(n)) for n in bundled_skill_names()},
        "installed": {p: Path(p).exists() for p in state.get("skills", {})},
        "user_root": str(skills_root()),
    }


# 旧 skill：功能已由随包 skill 取代。存在时提示用户删除（或由 install 覆盖升级）。
LEGACY_SKILLS = {
    "nmr-check-markup": "skill.legacy.nmr_check_why",
}


def legacy_hints(root: Path | None = None) -> list[str]:
    root = root or skills_root()
    hints = []
    for name, why_key in LEGACY_SKILLS.items():
        if (root / name / "SKILL.md").is_file():
            hints.append(i18n.t("skill.legacy.overlap_hint", path=root / name, why=i18n.t(why_key)))
    return hints


AGENT_HINTS = (
    "提示：.agents/skills 是 Agent Skills 的通用位置，不同 agent 可能要求的位置不同：",
    "  pi            ~/.agents/skills 或 项目/.agents/skills（本次安装位置即可）",
    "  Claude Code   ~/.claude/skills/（可建符号链接或复制到那里）",
    "  Codex         ~/.codex/skills/ 或在 AGENTS.md 里写明 skill 路径",
    "  其他 agent    查其文档中的 skills 目录，把本目录复制/链接过去即可",
)


def agent_hints(lang: str | None = None) -> tuple[str, ...]:
    return tuple(i18n.t("skill.agent_hints.block", lang=lang).splitlines())


def _now() -> str:
    import datetime

    return datetime.datetime.now().isoformat(timespec="seconds")


class SkillInstallError(Exception):
    pass
