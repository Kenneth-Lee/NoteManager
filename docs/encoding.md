# 源文件编码

## 统一读取入口

构建器、索引器、引用解析、daemon 读源码文本都经 `notemanager.encoding.read_source_text`，
不再各自 `read_text(encoding="utf-8")`。返回 `(文本, 警告或 None)`：

1. 有 BOM 按 BOM：UTF-8 BOM 直接去；UTF-16/UTF-32（Windows 记事本“Unicode”存的 `.md`
   以 `FF FE` 开头）按 BOM 解码，附警告“建议另存为 UTF-8”。
2. 无 BOM 先按 UTF-8；失败且不含 NUL 字节时按 GB18030（Windows 中文环境常见），附警告。
3. 都失败抛 `SourceDecodeError`（信息带前几个字节与“另存为 UTF-8”的建议）。

## 逐文件隔离

`full_build` / `update_file` 对每个文件单独捕获异常：读不出或渲染器内部错误的文件产出
**占位页**（页面上写明原因）并在诊断里记一条 `error`（`nmr diag` 能列出），进度输出
`⚠ 跳过 <文件>：<原因>`，其余文件与索引照常构建。添加目录因此不会再因为一个文件而整体失败。

警告（UTF-16 / GB18030 回退）记为诊断 `warn`，级别为 info 的块事实不受影响。

## 背景用户反馈

v0.6.0 之前 Windows 上添加 `d:\work` 报“构建失败：'utf-8' codec can't decode byte 0xff in
position 0”，而命令行添加不报错。两条路径在代码上本就共用 `_add_directory_impl →
full_build`，差异来自环境（文件/目录不同），不是重复逻辑；真正的架构问题是读源码没有统一
入口——引用解析与索引器各自 `except UnicodeDecodeError: continue` 静默跳过，只有构建器炸。

## 大小上限

`read_source_text` 对单个源文件有上限 `MAX_SOURCE_BYTES`（默认 64 MB，环境变量
`NMR_MAX_SOURCE_BYTES` 可调）。超限抛 `SourceTooLargeError`（`SourceDecodeError` 的子类），
走同一条逐文件隔离路径：占位页 + 诊断 error，不把文件读进内存（Windows 用户反馈过 nmrd 提交内存达 90 GB，
最可能是巨型文本文件被当成笔记读入；这类资源问题由系统工具排查，nmr 不另做报表）。
