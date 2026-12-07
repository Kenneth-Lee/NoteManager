"""把随包的 nmr skill 装到 Agent Skills 目录，让 AI 助手会用 nmr 展示笔记与诊断。

skill 本体是 ``notemanager/skills/nmr/SKILL.md``（纯说明，不含代码）。``nmr skill install``
只做一件事：把那个目录复制到 ``~/.agents/skills/nmr/``（``--project`` 则是
``<当前仓库>/.agents/skills/nmr/``），并在 ``~/.NoteManager/skill/install.json`` 记下去向；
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

HOME_NM_DIR = Path.home() / ".NoteManager"
SKILL_NAME = "nmr"


def bundled_skill_dir() -> Path:
    return Path(__file__).resolve().parent / "skills" / SKILL_NAME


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


def user_target_dir() -> Path:
    return Path.home() / ".agents" / "skills" / SKILL_NAME


def project_target_dir(cwd: Path | None = None) -> Path:
    """当前仓库的 .agents/skills/nmr；不在 git 仓库里就用当前目录。"""
    cur = (cwd or Path.cwd()).resolve()
    for cand in [cur, *cur.parents]:
        if (cand / ".git").exists():
            return cand / ".agents" / "skills" / SKILL_NAME
    return cur / ".agents" / "skills" / SKILL_NAME


def is_ours(skill_dir: Path) -> bool:
    """目录里的 SKILL.md 是不是我们的（frontmatter name: nmr），避免删别人的东西。"""
    md = skill_dir / "SKILL.md"
    if not md.is_file():
        return False
    try:
        head = md.read_text(encoding="utf-8", errors="replace")[:600]
    except OSError:
        return False
    return head.startswith("---") and f"name: {SKILL_NAME}" in head


def install(target: Path, *, dry_run: bool = False) -> dict:
    src = bundled_skill_dir()
    if not (src / "SKILL.md").is_file():
        raise SkillInstallError(f"安装包里缺少 skill: {src}")
    existed = target.exists()
    if existed and not is_ours(target) and not dry_run:
        raise SkillInstallError(
            f"{target} 已存在且看起来不是 nmr 的 skill（SKILL.md 没有 name: nmr），不覆盖；"
            "请先手动处理该目录"
        )
    if dry_run:
        print(f"[dry-run] 将复制 {src} -> {target}")
        return {"path": str(target), "dry_run": True}
    if target.exists():
        shutil.rmtree(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, target)
    state = _load_state()
    state["skills"][str(target)] = {"installed_at": _now()}
    _save_state(state)
    return {"path": str(target), "replaced": existed}


def uninstall(target: Path | None, *, dry_run: bool = False) -> dict:
    state = _load_state()
    recorded = state.get("skills", {})
    targets = [target] if target is not None else [Path(p) for p in recorded]
    removed: list[str] = []
    for t in targets:
        if not t.exists():
            recorded.pop(str(t), None)
            continue
        if not is_ours(t):
            print(f"跳过 {t}：不是 nmr 的 skill。", file=sys.stderr)
            recorded.pop(str(t), None)
            continue
        if dry_run:
            print(f"[dry-run] 将删除 {t}")
        else:
            shutil.rmtree(t)
            removed.append(str(t))
        recorded.pop(str(t), None)
    if not dry_run:
        _save_state(state)
    return {"removed": removed}


def status() -> dict:
    state = _load_state()
    return {
        "bundled": str(bundled_skill_dir()),
        "installed": {p: Path(p).exists() for p in state.get("skills", {})},
        "user_default": str(user_target_dir()),
    }


# 旧 skill：功能已并入 nmr（check 自检 → §3，review 清单 → §4）。存在时提示用户删除。
LEGACY_SKILLS = {
    "nmr-check-markup": "nmr check 自检已并入 nmr skill（§3）",
    "refer-to-code": "成批位置清单已并入 nmr skill（§4，行格式加了行文本锚点，并可用 nmr diag 在 Web UI 打开）",
}


def legacy_hints(skills_root: Path | None = None) -> list[str]:
    root = skills_root or (Path.home() / ".agents" / "skills")
    hints = []
    for name, why in LEGACY_SKILLS.items():
        if (root / name / "SKILL.md").is_file():
            hints.append(f"提示：{root / name} 与 nmr skill 重叠（{why}），建议删除以免触发冲突。")
    return hints


AGENT_HINTS = (
    "提示：.agents/skills 是 Agent Skills 的通用位置，不同 agent 可能要求的位置不同：",
    "  pi            ~/.agents/skills 或 项目/.agents/skills（本次安装位置即可）",
    "  Claude Code   ~/.claude/skills/（可建符号链接或复制到那里）",
    "  Codex         ~/.codex/skills/ 或在 AGENTS.md 里写明 skill 路径",
    "  其他 agent    查其文档中的 skills 目录，把本目录复制/链接过去即可",
)


def _now() -> str:
    import datetime

    return datetime.datetime.now().isoformat(timespec="seconds")


class SkillInstallError(Exception):
    pass
