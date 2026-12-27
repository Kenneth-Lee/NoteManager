"""Helpers for reading, validating and atomically writing config.json.

The daemon owns the runtime interpretation of the config; this module only
deals with the file representation so the Web config editor and the daemon's
own merge-on-write paths use the same rules.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import tempfile
import threading
from pathlib import Path

from notemanager import editor_launcher
from notemanager import i18n

CONFIG_WRITE_LOCK = threading.Lock()

# Values accepted by the Web config editor. Unknown top-level keys are allowed
# so future fields do not get dropped by an older editor.
# 配置模型（docs/config-model.md）：nmrd 内存是真相，config.json 是持久化副本。
# 程序修改一律改内存再写回文件；手改文件只在 nmr reload 时读入。每个键归入一类：
# - 启动参数：改了要重启才生效（文件里的值是“期望值”，与运行值不一致时提示）
# - 即时生效：改内存即生效，不提示
# - 运行时状态：可在线增删（directories），reload 时对账
STARTUP_KEYS = ("port", "web_port", "transport", "socket_path")
LIVE_KEYS = ("language", "editor", "image_editors", "default_project", "appearance", "max_windows", "alias", "aliases")
STATE_KEYS = ("directories",)
KEY_LABELS = {
    "port": "TCP 端口", "web_port": "Web 端口", "transport": "传输方式", "socket_path": "Socket 路径",
    "language": "界面语言",
    "editor": "外部编辑器", "image_editors": "图片/资源外部编辑器", "default_project": "默认工程",
    "directories": "监控目录",
    "appearance": "外观",
    "max_windows": "窗口数上限",
    "alias": "命令别名",
    "aliases": "命令别名",
}
_KEY_LABEL_KEYS = {
    "port": "config.label.port",
    "web_port": "config.label.web_port",
    "transport": "config.label.transport",
    "socket_path": "config.label.socket_path",
    "language": "config.label.language",
    "editor": "config.label.editor",
    "image_editors": "config.label.image_editors",
    "default_project": "config.label.default_project",
    "directories": "config.label.directories",
    "appearance": "config.label.appearance",
    "max_windows": "config.label.max_windows",
    "alias": "config.label.alias",
    "aliases": "config.label.aliases",
}


def key_label(key: str, *, lang: str | None = None) -> str:
    label_key = _KEY_LABEL_KEYS.get(key)
    return i18n.t(label_key, lang=lang) if label_key else key

KNOWN_KEYS = {
    "directories",
    "default_project",
    "language",
    "editor",
    "image_editors",
    "port",
    "web_port",
    "transport",
    "socket_path",
    "appearance",
    "max_windows",
    "alias",
    "aliases",
}

# ---- 命令别名（类似 Git alias：仅限展开为 nmr 自身子命令前缀，禁覆盖内置命令、不执行外部 !shell）----
BUILTIN_COMMANDS: frozenset[str] = frozenset({
    "start", "stop", "launch", "desktop", "skill", "status", "add",
    "reload", "remove", "list", "rebuild", "export", "convert",
    "search", "searche", "view", "check", "diag", "temp",
    "set-default-project", "set-default-window",
})
LEGACY_COMMAND_ALIASES: dict[str, str] = {
    "default": "set-default-project",
    "main": "set-default-window",
}
RESERVED_COMMANDS: frozenset[str] = BUILTIN_COMMANDS | frozenset(LEGACY_COMMAND_ALIASES)
ALIAS_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_FORBIDDEN_ALIAS_TOKENS = frozenset({"|", ";", "&&", ">", ">>", "<"})
_CLI_PROGRAM_NAMES = frozenset({"nmr", "notemanager"})


class AliasExpansionError(ValueError):
    """Raised when an invoked user command alias has an invalid or cyclic definition."""


def parse_alias_tokens(raw) -> tuple[list[str] | None, str | None]:
    """把一条命令别名的定义解析成 argv 词列表，返回 (tokens, error)。"""
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None, i18n.t("config.alias.empty")
        if text.startswith("!"):
            return None, i18n.t("config.alias.no_shell")
        try:
            tokens = shlex.split(text, posix=(os.name != "nt"))
        except ValueError as e:
            return None, i18n.t("config.alias.quote_err", err=e)
        if os.name == "nt":
            cleaned = []
            for token in tokens:
                if len(token) >= 2 and token[0] == token[-1] and token[0] in ('"', "'"):
                    token = token[1:-1]
                cleaned.append(token)
            tokens = cleaned
    elif isinstance(raw, (list, tuple)):
        if not raw:
            return None, i18n.t("config.alias.empty")
        if not all(isinstance(x, str) for x in raw):
            return None, i18n.t("config.alias.array_str")
        tokens = [str(x) for x in raw]
        if not tokens[0].strip():
            return None, i18n.t("config.alias.first_empty")
    else:
        return None, i18n.t("config.alias.bad_type")

    if not tokens:
        return None, i18n.t("config.alias.empty")
    if tokens[0].lstrip().startswith("!"):
        return None, i18n.t("config.alias.no_shell")
    if any(("\n" in t) or ("\r" in t) or ("\x00" in t) for t in tokens):
        return None, i18n.t("config.alias.ctrl_char")
    if any(t in _FORBIDDEN_ALIAS_TOKENS for t in tokens):
        return None, i18n.t("config.alias.no_pipe")
    if tokens[0] in _CLI_PROGRAM_NAMES:
        return None, i18n.t("config.alias.no_prog_prefix", prog=tokens[0])
    return tokens, None


def extract_aliases(cfg: dict | None) -> dict:
    """从配置对象提取命令别名：以 Git 风格的 'alias' 为主，同时兼容 'aliases'。"""
    if not isinstance(cfg, dict):
        return {}
    out: dict = {}
    raw_plural = cfg.get("aliases")
    if isinstance(raw_plural, dict):
        out.update(raw_plural)
    raw_singular = cfg.get("alias")
    if isinstance(raw_singular, dict):
        out.update(raw_singular)
    return out


def validate_aliases(aliases, *, field_name: str = "alias") -> list[str]:
    """校验 config.json 中的 alias / aliases 字段，返回错误列表。"""
    if aliases is None:
        return []
    if not isinstance(aliases, dict):
        return [i18n.t("config.alias.must_be_object", field=field_name)]
    errors: list[str] = []
    parsed: dict[str, list[str]] = {}
    for name, raw in aliases.items():
        if not isinstance(name, str) or not ALIAS_NAME_RE.match(name):
            errors.append(i18n.t("config.alias.bad_name", name=name))
            continue
        if name in RESERVED_COMMANDS:
            errors.append(i18n.t("config.alias.builtin_override", name=name))
            continue
        tokens, err = parse_alias_tokens(raw)
        if err or not tokens:
            errors.append(i18n.t("config.alias.item_err", name=name, err=err or i18n.t("config.alias.invalid_def")))
            continue
        parsed[name] = tokens

    for name, tokens in parsed.items():
        seen = {name}
        cur_first = tokens[0]
        while True:
            if cur_first in RESERVED_COMMANDS:
                break
            if cur_first in parsed:
                if cur_first in seen:
                    errors.append(i18n.t("config.alias.cycle", name=name))
                    break
                seen.add(cur_first)
                cur_first = parsed[cur_first][0]
                continue
            if cur_first in aliases:
                # 指向了另一条本轮已报错的别名，不重复报“未知子命令”
                break
            errors.append(i18n.t("config.alias.unknown_target", name=name, target=cur_first))
            break
    return errors


def format_alias_value(raw) -> str:
    """把别名定义格式化为单行可读文本（供 --help 展示）。"""
    if isinstance(raw, str):
        return raw.strip()
    if isinstance(raw, (list, tuple)):
        return " ".join(shlex.quote(str(x)) for x in raw)
    return str(raw)


def expand_command_alias(argv: list[str], aliases: dict | None) -> list[str]:
    """按 Git 风格展开 CLI 首参数命令别名（内置命令始终优先，支持别名链并检测循环）。"""
    out = list(argv)
    if not out or out[0].startswith("-"):
        return out
    if out[0] in RESERVED_COMMANDS:
        out[0] = LEGACY_COMMAND_ALIASES.get(out[0], out[0])
        return out
    if not isinstance(aliases, dict) or out[0] not in aliases:
        return out

    origin = out[0]
    seen: set[str] = set()
    while out and not out[0].startswith("-") and out[0] not in RESERVED_COMMANDS and out[0] in aliases:
        name = out[0]
        if name in seen:
            raise AliasExpansionError(i18n.t("config.alias.cycle", name=origin))
        seen.add(name)
        tokens, err = parse_alias_tokens(aliases[name])
        if err or not tokens:
            raise AliasExpansionError(i18n.t("config.alias.item_err", name=name, err=err or i18n.t("config.alias.invalid_def")))
        out = [*tokens, *out[1:]]

    if out and out[0] in LEGACY_COMMAND_ALIASES:
        out[0] = LEGACY_COMMAND_ALIASES[out[0]]
    return out


# ---- 外观（docs/appearance.md）：少数关键排版参数，全局一份，即时生效 ----
# 默认值与 CSS 里的 var() 回退值一致；配置里只写改过的字段。
APPEARANCE_DEFAULTS = {
    "font_size": 16,          # 正文字号 px，14–22
    "line_height": 1.6,       # 行高，1.4–2.2
    "font_family": "sans",    # sans | serif | mono | 自定义字体串
    "content_width": 0,       # 正文最大宽度 px，720–1200；0 = 不限（铺满，默认）
    "code_size": 13,          # 代码块字号 px，12–20（浏览器等宽默认 13px）
    "code_family": "mono",    # mono | 自定义字体串
    "editor_size": 13,        # 源码编辑器字号 px，12–20
    "bg_color": "",           # 页面背景色，#rgb / #rrggbb / 颜色名；空 = 跟主题
    "text_color": "",         # 正文文字色；空 = 跟主题
    "bg_pattern": "",         # 背景纹理：dots / grid / lines / paper；空 = 无
    "bg_image": "",           # "uploaded" = 用上传的图片（~/.NoteManager/appearance-bg.*）
    "bg_opacity": 0.4,        # 背景图片/纹理的不透明度 0.1–1（叠在背景色/主题之上）
    "theme": "",              # 页面主题：modern / paper；空 = 跟工程 .nmrui.json 的 render_theme
}
APPEARANCE_THEMES = {"modern": "notemanager-theme-modern.css", "paper": "notemanager-theme-paper.css"}
# 背景纹理：纯 CSS 渐变，随 bg_opacity 半透明地叠在背景色/主题之上
APPEARANCE_PATTERNS = {
    "dots": ("radial-gradient(circle, #8aa0b4 1px, transparent 1.2px)", "22px 22px"),
    "grid": ("linear-gradient(#9fb3c8 1px, transparent 1px), linear-gradient(90deg, #9fb3c8 1px, transparent 1px)", "28px 28px"),
    "lines": ("linear-gradient(180deg, transparent 97%, #9fb3c8 97%)", "100% 30px"),
    "paper": ("radial-gradient(circle at 20% 30%, rgba(160,140,100,.18) 0, transparent 40%),"
              " radial-gradient(circle at 75% 70%, rgba(120,140,170,.16) 0, transparent 45%),"
              " linear-gradient(180deg, rgba(0,0,0,.025), rgba(0,0,0,0))", "100% 100%"),
}
APPEARANCE_FONTS = {
    "sans": '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif',
    "serif": 'Georgia, "Noto Serif CJK SC", "Source Han Serif SC", "Songti SC", SimSun, serif',
    "mono": 'ui-monospace, "Cascadia Mono", "SF Mono", "Segoe UI Mono", Menlo, Consolas, monospace',
}
_COLOR_RE = None


def _is_color(value: str) -> bool:
    global _COLOR_RE
    if _COLOR_RE is None:
        import re as _re
        _COLOR_RE = _re.compile(r"^(#[0-9a-fA-F]{3}|#[0-9a-fA-F]{6}|[a-zA-Z]{3,20})$")
    return bool(_COLOR_RE.match(value))


def _is_font_stack(value: str) -> bool:
    """自定义字体串：只允许字体名、逗号、引号、空格——不能带 ; { } url( 等，防止注入 CSS。"""
    import re as _re
    if not value or len(value) > 300:
        return False
    if any(ch in value for ch in ";{}<>\\@"):
        return False
    return bool(_re.match(r"^[A-Za-z0-9_,\"' \-]+$", value))


def _clamp(value, lo: float, hi: float, default):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    v = round(v, 2)
    return type(default)(min(hi, max(lo, v))) if isinstance(default, int) else min(hi, max(lo, v))


def normalize_appearance(data) -> dict:
    """校验并归一化外观参数：非法值回默认，等于默认的字段不写。返回 dict。"""
    out: dict = {}
    if not isinstance(data, dict):
        return out
    d = APPEARANCE_DEFAULTS
    cw = _clamp(data.get("content_width", 0), 0, 1200, 0)
    if cw >= 720:
        out["content_width"] = int(cw)
    elif cw > 0:
        out["content_width"] = 720
    for key, lo, hi in (("font_size", 14, 22), ("line_height", 1.4, 2.2),
                        ("code_size", 12, 20), ("editor_size", 12, 20)):
        v = _clamp(data.get(key, d[key]), lo, hi, d[key])
        if v != d[key]:
            out[key] = v
    ff = str(data.get("font_family") or "").strip()
    if ff and ff != d["font_family"] and (ff in APPEARANCE_FONTS or _is_font_stack(ff)):
        out["font_family"] = ff
    cf = str(data.get("code_family") or "").strip()
    if cf and cf != d["code_family"] and (cf in APPEARANCE_FONTS or _is_font_stack(cf)):
        out["code_family"] = cf
    for key in ("bg_color", "text_color"):
        v = str(data.get(key) or "").strip()
        if v and _is_color(v):
            out[key] = v
    pat = str(data.get("bg_pattern") or "").strip().lower()
    if pat in APPEARANCE_PATTERNS:
        out["bg_pattern"] = pat
    if str(data.get("bg_image") or "").strip().lower() == "uploaded":
        out["bg_image"] = "uploaded"
    theme = str(data.get("theme") or "").strip().lower()
    if theme in APPEARANCE_THEMES:
        out["theme"] = theme
    op = _clamp(data.get("bg_opacity", d["bg_opacity"]), 0.1, 1.0, d["bg_opacity"])
    if op != d["bg_opacity"] and ("bg_pattern" in out or "bg_image" in out):
        out["bg_opacity"] = op
    return out


def appearance_css_vars(appearance: dict) -> str:
    """把外观参数变成 `:root{--nm-…: …}` 声明；没有改动的字段不出现（CSS 里有回退默认）。"""
    ap = normalize_appearance(appearance)
    decl = []
    if "font_size" in ap:
        decl.append(f"--nm-font-size: {ap['font_size']}px")
        
    if "line_height" in ap:
        decl.append(f"--nm-line-height: {ap['line_height']}")
    if "font_family" in ap:
        decl.append(f"--nm-font-family: {APPEARANCE_FONTS.get(ap['font_family'], ap['font_family'])}")
    if "content_width" in ap:
        decl.append(f"--nm-content-width: {ap['content_width']}px")
    if "code_size" in ap:
        decl.append(f"--nm-code-size: {ap['code_size']}px")
    if "code_family" in ap:
        decl.append(f"--nm-code-family: {APPEARANCE_FONTS.get(ap['code_family'], ap['code_family'])}")
    if "editor_size" in ap:
        decl.append(f"--nm-editor-size: {ap['editor_size']}px")
    if "bg_color" in ap:
        decl.append(f"--nm-page-bg: {ap['bg_color']}")
    if "text_color" in ap:
        decl.append(f"--nm-text-color: {ap['text_color']}")
    decl = [x for x in decl if x]
    return ":root{" + ";".join(decl) + ";}" if decl else ""


def appearance_background_css(ap: dict) -> str:
    """背景纹理/图片：body::before 一层半透明叠加（z-index -1，在内容之下、主题背景之上）。"""
    layers = []
    if ap.get("bg_image") == "uploaded":
        layers.append("url(/api/appearance_bg) center/cover no-repeat")
    if ap.get("bg_pattern") in APPEARANCE_PATTERNS:
        img, size = APPEARANCE_PATTERNS[ap["bg_pattern"]]
        layers.append(f"{img}")
        size_decl = f"background-size:{size};"
    else:
        size_decl = ""
    if not layers:
        return ""
    return ("body::before{content:'';position:fixed;inset:0;z-index:-1;pointer-events:none;"
            f"background:{','.join(layers)};{size_decl}opacity:{ap.get('bg_opacity', APPEARANCE_DEFAULTS['bg_opacity'])};}}")


def appearance_theme_html(appearance: dict, prefix: str) -> str:
    """全局主题：服务时注入一个 <link>（在工程自己链接的主题之后，所以全局覆盖工程）。"""
    theme = normalize_appearance(appearance).get("theme")
    if not theme:
        return ""
    return f'<link id="nm-appearance-theme" rel="stylesheet" href="{prefix}_static/{APPEARANCE_THEMES[theme]}">'


def appearance_style_html(appearance: dict) -> str:
    """注入到页面 </head> 前的 <style>：变量 + 背景/文字色应用（空 = 不注入）。"""
    css = appearance_css_vars(appearance)
    ap = normalize_appearance(appearance)
    extra = appearance_background_css(ap)
    if "bg_color" in ap:
        extra += "body{background:var(--nm-page-bg) !important;}"
    if "text_color" in ap:
        extra += "body{color:var(--nm-text-color);}.nm-content{color:var(--nm-text-color);}"
    if not css and not extra:
        return ""
    return f'<style id="nm-appearance">{css}{extra}</style>'


class ConfigValidationError(ValueError):
    """Raised when a config text cannot be used as a JSON object."""


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_text(path: Path) -> tuple[str | None, str | None]:
    """Return (text, sha256); text is None when the file does not exist."""
    if not path.is_file():
        return None, None
    text = path.read_text(encoding="utf-8")
    return text, sha256_text(text)


def _file_mode(path: Path) -> int | None:
    try:
        return path.stat().st_mode & 0o777
    except OSError:
        return None


def write_text_atomic(path: Path, text: str, mode: int | None = None) -> None:
    """Write *text* to *path* via a temporary file and os.replace()."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent),
    )
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        if mode is not None:
            try:
                os.chmod(tmp, mode)
            except OSError:
                pass
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def backup_file(path: Path, backup_path: Path) -> Path | None:
    """Copy the current config to backup_path; return None when absent."""
    if not path.is_file():
        return None
    backup_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, backup_path)
    return backup_path


def parse_config_text(text: str) -> dict:
    """Parse and require a top-level JSON object."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ConfigValidationError(
            i18n.t("config.err.json_syntax", line=e.lineno, col=e.colno, msg=e.msg)
        ) from e
    if not isinstance(data, dict):
        raise ConfigValidationError(i18n.t("config.err.top_not_object"))
    return data


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def validate_config_data(data: dict) -> tuple[list[str], list[str]]:
    """Validate known fields.

    Returns (errors, warnings).  Errors block saving; warnings are shown to the
    user but still allow saving.
    """
    errors: list[str] = []
    warnings: list[str] = []
    sep = ", " if i18n.get_language() == "en" else "、"

    directories = data.get("directories", [])
    if not isinstance(directories, list) or not all(isinstance(d, str) for d in directories):
        errors.append(i18n.t("config.err.directories_type"))
        directories = []
    else:
        missing = [d for d in directories if d and not Path(d).expanduser().is_dir()]
        if missing:
            warnings.append(i18n.t("config.warn.missing_dirs", dirs=sep.join(missing)))

    default_project = data.get("default_project")
    max_windows = data.get("max_windows")
    if max_windows is not None and (not _is_int(max_windows) or max_windows < 0):
        errors.append(i18n.t("config.err.max_windows"))
    if "appearance" in data and not isinstance(data["appearance"], dict):
        errors.append(i18n.t("config.err.appearance_type"))
    if default_project is not None and not isinstance(default_project, str):
        errors.append(i18n.t("config.err.default_project_type"))
    elif default_project and directories and default_project not in directories:
        warnings.append(i18n.t("config.warn.default_project_unlisted"))

    for key in ("port", "web_port"):
        value = data.get(key)
        if value is None:
            continue
        if not _is_int(value):
            errors.append(i18n.t("config.err.port_int", key=key))
        elif not 1 <= value <= 65535:
            errors.append(i18n.t("config.err.port_range", key=key))

    port = data.get("port")
    web_port = data.get("web_port")
    if _is_int(port) and _is_int(web_port) and port == web_port:
        errors.append(i18n.t("config.err.ports_equal"))

    transport = data.get("transport")
    if transport is not None:
        if not isinstance(transport, str) or transport.lower() not in ("unix", "tcp"):
            errors.append(i18n.t("config.err.transport_invalid"))
        elif os.name == "nt" and transport.lower() == "unix":
            errors.append(i18n.t("config.err.transport_win_unix"))
        else:
            transport = transport.lower()

    socket_path = data.get("socket_path")
    effective_transport = transport or ("tcp" if os.name == "nt" else "unix")
    if socket_path is not None:
        if not isinstance(socket_path, str):
            errors.append(i18n.t("config.err.socket_path_type"))
        elif effective_transport == "unix" and socket_path and not Path(socket_path).is_absolute():
            errors.append(i18n.t("config.err.socket_path_abs"))

    editor = data.get("editor")
    if editor is not None:
        if isinstance(editor, str):
            if not editor.strip():
                warnings.append(i18n.t("config.warn.editor_empty_str"))
        elif isinstance(editor, (list, tuple)):
            if not all(isinstance(x, str) for x in editor):
                errors.append(i18n.t("config.err.editor_array_str"))
        else:
            errors.append(i18n.t("config.err.editor_type"))

    if "language" in data and data.get("language") is not None:
        if not i18n.is_valid_lang_mode(data.get("language")):
            errors.append(i18n.t("config.err.language_invalid"))

    has_alias = "alias" in data
    has_aliases = "aliases" in data
    if has_alias and not isinstance(data.get("alias"), (dict, type(None))):
        errors.extend(validate_aliases(data.get("alias"), field_name="alias"))
    if has_aliases and not isinstance(data.get("aliases"), (dict, type(None))):
        errors.extend(validate_aliases(data.get("aliases"), field_name="aliases"))
    if (has_alias and isinstance(data.get("alias"), dict)) or (has_aliases and isinstance(data.get("aliases"), dict)):
        errors.extend(validate_aliases(extract_aliases(data), field_name="alias"))

    return errors, warnings


def editor_command_warning(data: dict) -> str | None:
    """Return a warning when an explicitly configured editor cannot be found."""
    editor = data.get("editor")
    if editor is None:
        return None
    try:
        command, err = editor_launcher.build_editor_command(
            editor, Path("__nm_config_check__.md"),
        )
    except Exception as e:
        return i18n.t("config.warn.editor_parse", err=e)
    if err:
        return i18n.t("config.warn.editor_unavailable", err=err)
    if not command:
        return i18n.t("config.warn.editor_empty")
    return None


def dump_config(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"
