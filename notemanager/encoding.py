"""源文件文本读取的统一入口（docs/encoding.md）。

构建器、索引器、daemon 读源码文本都应经 ``read_source_text``，而不是各自
``read_text(encoding="utf-8")``——各自为政时，同一批文件有的地方炸、有的地方静默跳过。

规则：
1. 有 BOM 按 BOM（UTF-8 BOM / UTF-16 LE / UTF-16 BE）；UTF-16 会附警告，建议另存为 UTF-8。
2. 无 BOM 先按 UTF-8；失败再按 GB18030（Windows 中文环境常见），附警告。
3. 都失败抛 ``SourceDecodeError``（带前几个字节，便于定位），调用方决定是跳过还是报错。
"""
from __future__ import annotations

import codecs
from pathlib import Path

_BOM_UTF32_LE = b"\xff\xfe\x00\x00"
_BOM_UTF32_BE = b"\x00\x00\xfe\xff"


class SourceDecodeError(Exception):
    """无法识别源文件编码。"""

    def __init__(self, path: Path | str, head: bytes):
        self.path = str(path)
        self.head = head
        super().__init__(
            f"无法识别文件编码（前几个字节 {head[:8].hex(' ')}），不是 UTF-8/UTF-16/GB18030；"
            f"请用编辑器另存为 UTF-8：{path}"
        )


def read_source_text(path: Path | str) -> tuple[str, str | None]:
    """读取源文件文本，返回 ``(文本, 警告或 None)``。

    无法识别编码时抛 ``SourceDecodeError``；IO 错误原样抛出。
    """
    p = Path(path)
    raw = p.read_bytes()
    if not raw:
        return "", None
    if raw.startswith(codecs.BOM_UTF8):
        return raw.decode("utf-8-sig"), None
    if raw.startswith(_BOM_UTF32_LE) or raw.startswith(_BOM_UTF32_BE):
        enc = "utf-32-le" if raw.startswith(_BOM_UTF32_LE) else "utf-32-be"
        return raw.decode(enc), f"文件是 UTF-32 编码，已按 BOM 读取；建议另存为 UTF-8"
    if raw.startswith(codecs.BOM_UTF16_LE) or raw.startswith(codecs.BOM_UTF16_BE):
        enc = "utf-16"  # 带 BOM 的 utf-16 自动判断字节序并去掉 BOM
        return raw.decode(enc), f"文件是 UTF-16 编码，已按 BOM 读取；建议另存为 UTF-8"
    try:
        return raw.decode("utf-8"), None
    except UnicodeDecodeError:
        pass
    if b"\x00" in raw[:4096]:
        # 无 BOM 但含 NUL：多半是无 BOM 的 UTF-16 或二进制，GB18030 试出来也是乱码
        raise SourceDecodeError(p, raw[:8])
    try:
        return raw.decode("gb18030"), "文件不是 UTF-8，已按 GB18030 读取；建议另存为 UTF-8"
    except UnicodeDecodeError:
        raise SourceDecodeError(p, raw[:8]) from None
