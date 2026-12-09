"""引用定位的纯函数（docs/temp-links.md）：临时页里指向别的笔记/代码的链接怎么解析。

- ``#L11`` / ``#L11-28`` → 行或行范围（GitHub 风格锚点）；
- 可点开的代码/配置文件后缀；不在这个表里的本地文件当资源（图片等）处理。
被 daemon（链接改写）和 web（/temp/open）共用，所以单独成模块避免循环导入。
"""
from __future__ import annotations

import hashlib
import hmac
import re

TEMP_CODE_EXTS = frozenset({
    ".py", ".c", ".h", ".cpp", ".cc", ".hpp", ".hh", ".java", ".cs", ".js", ".mjs", ".ts", ".tsx", ".jsx",
    ".rs", ".go", ".rb", ".php", ".sh", ".bash", ".zsh", ".fish", ".ps1", ".bat", ".lua", ".pl",
    ".css", ".scss", ".less", ".html", ".htm", ".xml", ".svg", ".json", ".yaml", ".yml", ".toml",
    ".ini", ".cfg", ".conf", ".cmake", "mk", ".make", ".gradle", ".sql", ".vim", ".el", ".lisp", ".hs",
})
NOTE_EXTS = (".md", ".rst", ".txt")
# `#L11-13`（GitHub 风格）和 `#L11-L13`（人也常这么写）都认
_LINE_RE = re.compile(r"^L(\d+)(?:[-–]L?(\d+))?$", re.I)


def line_from_fragment(frag: str) -> str:
    """``#L11`` → ``"11"``，``#L11-28`` / ``#L11-L28`` → ``"11-28"``；不是行锚点返回空串。"""
    m = _LINE_RE.match((frag or "").strip())
    if not m:
        return ""
    a, b = m.group(1), m.group(2)
    return f"{a}-{b}" if b else a


def first_line(line_spec: str) -> int:
    """``"11-28"`` → 11；无/非法 → 0。"""
    head = (line_spec or "").split("-", 1)[0]
    return int(head) if head.isdigit() else 0


def sign_path(secret: str, path: str) -> str:
    """改写链接时给目标路径签名：/temp/open 对 base 之外的绝对路径只认带有效签名的
    （报告可以引用任意位置的分析对象源码，但随手编一个 URL 读不了任意文件）。"""
    return hmac.new(secret.encode("utf-8"), path.encode("utf-8"), hashlib.sha256).hexdigest()[:32]


def signature_ok(secret: str, path: str, sig: str) -> bool:
    return bool(sig) and hmac.compare_digest(sign_path(secret, path), sig)
