"""CLI, skill installer, and Windows desktop integration message catalog (`zh` / `en`)."""

from __future__ import annotations

MESSAGES: dict[str, dict[str, str]] = {
    # ---- Global & Parser ----
    "cli.app.description": {
        "zh": "本地笔记管理工具",
        "en": "Local note manager with CLI daemon and WebUI",
    },
    "cli.opt.version.help": {
        "zh": "显示 NoteManager 版本并退出",
        "en": "Show NoteManager version and exit",
    },
    "cli.opt.lang.help": {
        "zh": "指定本次命令的界面语言（zh 或 en，优先于配置文件）",
        "en": "Override UI language for this command (zh or en)",
    },
    "cli.subcommands.help": {
        "zh": "可用命令",
        "en": "Available commands",
    },
    "cli.epilog.aliases_title": {
        "zh": "自定义命令别名 (~/.NoteManager/config.json):",
        "en": "Custom command aliases (~/.NoteManager/config.json):",
    },
    "cli.warn.config_read_failed_no_alias": {
        "zh": "提示: 读取配置文件失败（{err}），自定义命令别名未加载",
        "en": "Hint: failed to read config file ({err}); custom command aliases were not loaded",
    },
    "cli.err.prefix": {
        "zh": "错误: {err}",
        "en": "Error: {err}",
    },
    "cli.hint.prefix": {
        "zh": "提示: {msg}",
        "en": "Hint: {msg}",
    },

    # ---- Daemon lifecycle & common errors ----
    "cli.daemon.starting": {
        "zh": "Daemon 未运行，正在启动...",
        "en": "Daemon is not running; starting...",
    },
    "cli.daemon.still_waiting": {
        "zh": "仍在等待 daemon 完成首次构建与恢复监控…",
        "en": "Still waiting for daemon to finish initial build and restore watchers…",
    },
    "cli.daemon.not_running": {
        "zh": "Daemon 未运行",
        "en": "Daemon is not running",
    },
    "cli.daemon.already_running": {
        "zh": "Daemon 已在运行 (PID: {pid})",
        "en": "Daemon is already running (PID: {pid})",
    },
    "cli.daemon.restart_hint": {
        "zh": "提示: 使用 nmr start --restart 重启",
        "en": "Hint: use 'nmr start --restart' to restart",
    },
    "cli.daemon.start_failed": {
        "zh": "错误: 无法启动 Daemon",
        "en": "Error: failed to start daemon",
    },
    "cli.daemon.connect_failed": {
        "zh": "错误: 无法连接 Daemon",
        "en": "Error: failed to connect to daemon",
    },
    "cli.daemon.connect_pid_failed": {
        "zh": "无法连接 Daemon（PID 存在但连接失败）",
        "en": "Cannot connect to daemon (PID exists but connection failed)",
    },
    "cli.daemon.stop_sent": {
        "zh": "已发送停止命令",
        "en": "Stop command sent",
    },
    "cli.daemon.stop_force_clean": {
        "zh": "无法连接 Daemon，强制清理",
        "en": "Cannot connect to daemon; cleaning up stale PID metadata",
    },
    "cli.daemon.stopping_pid": {
        "zh": "正在停止 Daemon (PID: {pid})...",
        "en": "Stopping daemon (PID: {pid})...",
    },
    "cli.daemon.stopping": {
        "zh": "正在停止...",
        "en": "Stopping...",
    },
    "cli.daemon.stop_connect_err": {
        "zh": "错误: 无法连接 Daemon，无法确认其已停止；请先检查 nmr status",
        "en": "Error: cannot connect to daemon to confirm shutdown; check 'nmr status' first",
    },
    "cli.daemon.stop_timeout_err": {
        "zh": "错误: Daemon 未在预期时间内退出，未启动新实例",
        "en": "Error: daemon did not exit in time; new instance was not started",
    },
    "cli.daemon.stop_force_kill": {
        "zh": "Daemon (PID: {pid}) 退出超时，正在强制终止旧进程...",
        "en": "Daemon (PID: {pid}) exit timed out; force-terminating old process...",
    },
    "cli.daemon.not_running_starting": {
        "zh": "Daemon 未运行，直接启动",
        "en": "Daemon is not running; starting directly",
    },

    # ---- Stale hint ----
    "cli.stale.header": {
        "zh": "提示: 检测到工程文件或渲染资源有变化，启动时未自动重建：",
        "en": "Hint: source files or renderer assets changed while stopped (not rebuilt automatically):",
    },
    "cli.stale.item_reason": {
        "zh": "  - {name}: {path}（{reason}）",
        "en": "  - {name}: {path} ({reason})",
    },
    "cli.stale.run_rebuild": {
        "zh": "  请执行: nmr rebuild",
        "en": "  Run: nmr rebuild",
    },
    "cli.stale.run_rebuild_proj": {
        "zh": "  或只重建指定工程: nmr rebuild -p <工程目录>",
        "en": "  Or rebuild one project: nmr rebuild -p <project>",
    },

    # ---- Status & Windows ----
    "cli.status.field.language": {
        "zh": "界面语言",
        "en": "UI language",
    },
    "cli.age.sec": {
        "zh": "{n}s 前",
        "en": "{n}s ago",
    },
    "cli.age.min": {
        "zh": "{n}m 前",
        "en": "{n}m ago",
    },
    "cli.age.hour": {
        "zh": "{n}h 前",
        "en": "{n}h ago",
    },
    "cli.win.none_open": {
        "zh": "  当前没有打开的窗口。",
        "en": "  No open windows.",
    },
    "cli.win.label_temp": {
        "zh": "(临时页)",
        "en": "(temp)",
    },
    "cli.win.label_console": {
        "zh": "(控制台)",
        "en": "(console)",
    },
    "cli.win.online_header": {
        "zh": "  在线窗口：",
        "en": "  Online windows:",
    },
    "cli.win.default_mark": {
        "zh": "[默认]",
        "en": "[main]",
    },
    "cli.status.version": {
        "zh": "NoteManager 版本: {version}",
        "en": "NoteManager version: {version}",
    },
    "cli.status.unknown": {
        "zh": "未知",
        "en": "unknown",
    },
    "cli.status.cli_version_mismatch": {
        "zh": "  CLI 版本: {version}（与 Daemon 不一致，建议重启 Daemon）",
        "en": "  CLI version: {version} (differs from daemon; restarting daemon is recommended)",
    },
    "cli.status.listen_unix": {
        "zh": "监听方式: unix ({socket_path})",
        "en": "Transport: unix ({socket_path})",
    },
    "cli.status.listen_tcp": {
        "zh": "监听端口: {port}",
        "en": "TCP port: {port}",
    },
    "cli.status.dir_count": {
        "zh": "监控目录数: {count}",
        "en": "Watched directories: {count}",
    },
    "cli.status.dir_stats": {
        "zh": "  [{idx}] {name}{marker} — {files} 文件, {refs} 交叉引用, {dtags} 文档标记, {indices} 索引, {last}",
        "en": "  [{idx}] {name}{marker} — {files} files, {refs} refs, {dtags} doc tags, {indices} index terms, {last}",
    },
    "cli.status.default_legend": {
        "zh": "  * = 默认工程",
        "en": "  * = default project",
    },
    "cli.status.stale_header": {
        "zh": "需要重建的工程:",
        "en": "Projects needing rebuild:",
    },
    "cli.status.stale_hint": {
        "zh": "  提示: 执行 nmr rebuild",
        "en": "  Hint: run 'nmr rebuild'",
    },
    "cli.status.win_main_ok": {
        "zh": "，默认窗口 {main}",
        "en": ", default window {main}",
    },
    "cli.status.win_main_reconnecting": {
        "zh": "，默认窗口 {main} 正在重连",
        "en": ", default window {main} reconnecting",
    },
    "cli.status.win_counted": {
        "zh": "，可计数窗口 {count}/{limit}",
        "en": ", counted windows {count}/{limit}",
    },
    "cli.status.win_unlimited": {
        "zh": "，窗口数不限",
        "en": ", unlimited windows",
    },
    "cli.status.win_line": {
        "zh": "窗口: {count}{suffix}",
        "en": "Windows: {count}{suffix}",
    },
    "cli.status.win_reconnect_hint": {
        "zh": "  提示: 默认窗口正在换页重连宽限期内；可用 nmr set-default-window <id> 手动切换。",
        "en": "  Hint: default window is within page-navigation reconnect grace period; use 'nmr set-default-window <id>' to switch.",
    },
    "cli.status.win_limit_hint": {
        "zh": "  提示: 可计数窗口已达上限 {limit}，--new 将复用最旧窗口（nmr set-default-window 查看列表）。",
        "en": "  Hint: counted windows reached limit {limit}; --new will reuse the oldest window (see 'nmr set-default-window').",
    },
    "cli.status.cfg_parse_err": {
        "zh": "配置: 无法解析（{err}）",
        "en": "Config: failed to parse ({err})",
    },
    "cli.status.cfg_pending": {
        "zh": "配置: 有未重启修改（{fields}）；执行 nmr start --restart 生效",
        "en": "Config: pending restart changes ({fields}); run 'nmr start --restart' to apply",
    },

    # ---- Add / Reload / Remove / List ----
    "cli.add.dir_not_found": {
        "zh": "错误: 目录不存在: {directory}",
        "en": "Error: directory does not exist: {directory}",
    },
    "cli.add.no_job_id": {
        "zh": "错误: Daemon 未返回 add 任务 ID",
        "en": "Error: daemon did not return an add job ID",
    },
    "cli.add.done_fallback": {
        "zh": "已添加监控: {directory}",
        "en": "Added watched directory: {directory}",
    },
    "cli.add.failed_fallback": {
        "zh": "添加失败",
        "en": "Failed to add directory",
    },
    "cli.reload.done": {
        "zh": "已重读配置文件。",
        "en": "Reloaded configuration file.",
    },
    "cli.reload.applied": {
        "zh": "  已生效: {fields}",
        "en": "  Applied live: {fields}",
    },
    "cli.reload.pending": {
        "zh": "  重启后生效: {fields}（nmr start --restart）",
        "en": "  Requires restart: {fields} (nmr start --restart)",
    },
    "cli.reload.no_changes": {
        "zh": "  没有变化。",
        "en": "  No changes.",
    },
    "cli.list.empty": {
        "zh": "没有监控中的目录",
        "en": "No watched directories",
    },
    "cli.list.header": {
        "zh": "监控目录 ({count}):",
        "en": "Watched directories ({count}):",
    },

    # ---- Project resolution, Search, Searche, View ----
    "cli.proj.none_watched": {
        "zh": "错误: 没有监控中的目录，请先使用 notemanager add 添加",
        "en": "Error: no watched directories; add one first with 'nmr add <dir>'",
    },
    "cli.proj.not_found": {
        "zh": "错误: 未找到工程 '{project}'",
        "en": "Error: project '{project}' not found",
    },
    "cli.proj.available": {
        "zh": "可用工程:",
        "en": "Available projects:",
    },
    "cli.win.opened_new": {
        "zh": "已在新窗口打开: {url}",
        "en": "Opened in new window: {url}",
    },
    "cli.win.new_id_hint": {
        "zh": "新窗口 id: {cid}（之后可用 --id 指定）",
        "en": "New window id: {cid} (reuse later with --id)",
    },
    "cli.win.opened_browser": {
        "zh": "已在浏览器打开: {url}",
        "en": "Opened in browser: {url}",
    },
    "cli.win.sent_view": {
        "zh": "已发送查看请求",
        "en": "View request sent",
    },
    "cli.win.target_unavailable": {
        "zh": "窗口 {target} 不可用",
        "en": "Window {target} is unavailable",
    },
    "cli.win.none_available": {
        "zh": "没有可用的窗口",
        "en": "No available window",
    },
    "cli.win.main_grace_hint": {
        "zh": "  默认窗口正在换页重连宽限期内。",
        "en": "  Default window is currently within page-navigation reconnect grace period.",
    },
    "cli.search.list_err": {
        "zh": "错误: 无法获取工程列表",
        "en": "Error: failed to fetch project list",
    },
    "cli.search.index_missing": {
        "zh": "未找到索引文件: {path}",
        "en": "Search index file not found: {path}",
    },
    "cli.search.terminal_only_hint": {
        "zh": "（没有可用的默认窗口，以上结果仅在终端显示）",
        "en": "(No default window available; results shown in terminal only)",
    },
    "cli.search.err.cli_with_window": {
        "zh": "错误: --cli/-c（仅终端显示）不能与 --id 或 --new（WebUI 窗口参数）同时使用",
        "en": "Error: --cli/-c (terminal only) cannot be combined with --id or --new (WebUI window options)",
    },
    "cli.searche.index_missing": {
        "zh": "错误: 搜索索引不存在: {path}",
        "en": "Error: search index does not exist: {path}",
    },
    "cli.searche.no_results": {
        "zh": "没有搜索结果",
        "en": "No search results",
    },
    "cli.searche.found_header": {
        "zh": "找到 {count} 个结果（显示前 30 条）：",
        "en": "Found {count} results (showing first 30):",
    },
    "cli.searche.prompt": {
        "zh": "选择编号（输入数字直接编辑，0 取消）: ",
        "en": "Select number to edit (0 to cancel): ",
    },
    "cli.searche.invalid_input": {
        "zh": "输入无效",
        "en": "Invalid input",
    },
    "cli.searche.out_of_range": {
        "zh": "编号越界",
        "en": "Selection out of range",
    },
    "cli.searche.dir_result": {
        "zh": "目录: {path}",
        "en": "Directory: {path}",
    },
    "cli.searche.no_source_map": {
        "zh": "该结果无法映射到源文件",
        "en": "Result cannot be mapped to a source file",
    },
    "cli.searche.no_editor_env": {
        "zh": "错误: 未设置 EDITOR 环境变量",
        "en": "Error: EDITOR environment variable is not set",
    },
    "cli.searche.editor_parse_err": {
        "zh": "错误: 无法解析 EDITOR（检查引号与空格）: {err}",
        "en": "Error: failed to parse EDITOR (check quotes and spaces): {err}",
    },
    "cli.searche.editor_empty": {
        "zh": "错误: EDITOR 解析结果为空",
        "en": "Error: EDITOR command is empty",
    },
    "cli.searche.editor_not_found": {
        "zh": "错误: 找不到编辑器「{exe}」。请确认其在 PATH 中。",
        "en": "Error: editor '{exe}' not found; make sure it is on PATH.",
    },
    "cli.searche.vscode_win_hint": {
        "zh": '提示: VS Code 可设置 EDITOR="code --wait"，或直接设为 code.cmd 的完整路径。',
        "en": 'Hint: for VS Code on Windows, set EDITOR="code --wait" or the full path to code.cmd.',
    },

    # ---- Rebuild, Export, Convert ----
    "cli.rebuild.no_job_id": {
        "zh": "错误: 未返回 job_id",
        "en": "Error: daemon did not return job_id",
    },
    "cli.rebuild.poll_disconnected": {
        "zh": "错误: 轮询进度时断开连接",
        "en": "Error: disconnected while polling rebuild progress",
    },
    "cli.rebuild.failed_fallback": {
        "zh": "重建失败",
        "en": "Rebuild failed",
    },
    "cli.rebuild.all_done": {
        "zh": "重建全部完成。",
        "en": "Rebuild completed.",
    },
    "cli.convert.note_missing": {
        "zh": "错误: 笔记不存在: {note}",
        "en": "Error: note does not exist: {note}",
    },
    "cli.convert.kind_dir": {
        "zh": "目录",
        "en": "directory",
    },
    "cli.convert.done": {
        "zh": "已转换: {note} -> {output}（{kind}）",
        "en": "Converted: {note} -> {output} ({kind})",
    },
    "cli.convert.proj_not_found": {
        "zh": "错误: 找不到工程 {spec}",
        "en": "Error: project not found: {spec}",
    },

    # ---- Temp, Diag, Check ----
    "cli.temp.delete_need_pattern": {
        "zh": "错误: delete 需要 pattern（* 表示全部，建议加引号）",
        "en": "Error: 'delete' requires a pattern ('*' for all; quote in shell)",
    },
    "cli.temp.empty": {
        "zh": "没有临时页面记录",
        "en": "No temporary page records",
    },
    "cli.temp.header": {
        "zh": "临时页面 ({count}):",
        "en": "Temporary pages ({count}):",
    },
    "cli.temp.flag_open": {
        "zh": "正在打开",
        "en": "currently open",
    },
    "cli.temp.flag_missing": {
        "zh": "源文件不存在",
        "en": "source missing",
    },
    "cli.temp.source_line": {
        "zh": "      源: {path}",
        "en": "      source: {path}",
    },
    "cli.temp.deleted_count": {
        "zh": "已删除 {count} 条临时记录",
        "en": "Deleted {count} temporary record(s)",
    },
    "cli.temp.skipped_open": {
        "zh": "；跳过 {count} 条正在打开的记录",
        "en": "; skipped {count} currently open record(s)",
    },
    "cli.diag.list_item": {
        "zh": "{id}  {count} 条  {created}",
        "en": "{id}  {count} items  {created}",
    },
    "cli.diag.no_lists": {
        "zh": "没有临时列表",
        "en": "No ad-hoc quickfix lists",
    },
    "cli.diag.dropped": {
        "zh": "已丢弃",
        "en": "Dropped",
    },
    "cli.diag.registered": {
        "zh": "已注册临时列表 {qid}：{total} 条（error {err} · warn {warn} · info {info}）",
        "en": "Registered ad-hoc list {qid}: {total} items (error {err} · warn {warn} · info {info})",
    },
    "cli.diag.relocated": {
        "zh": "行号按锚点校正：{count} 条",
        "en": "Line numbers relocated by anchor: {count} items",
    },
    "cli.diag.unmatched": {
        "zh": "锚点在文件里找不到（行号按清单原样，可能定位不准）：{count} 条",
        "en": "Anchors not found in file (using raw line numbers): {count} items",
    },
    "cli.diag.targets": {
        "zh": "目标解析：{kinds}（共 {total} 个文件）",
        "en": "Resolved targets: {kinds} ({total} files total)",
    },
    "cli.diag.no_openable": {
        "zh": "提示: 没有能打开的目标（路径不在任何监控目录，也不在当前目录下）",
        "en": "Hint: no openable target found (paths are neither in watched projects nor under current directory)",
    },
    "cli.diag.opened_webui": {
        "zh": "已在 Web UI 打开: {path}（quickfix 列表模式）",
        "en": "Opened in Web UI: {path} (quickfix list mode)",
    },
    "cli.diag.open_failed": {
        "zh": "提示: 未能打开页面: {err}",
        "en": "Hint: failed to open page: {err}",
    },
    "cli.diag.need_file": {
        "zh": "错误: 请提供源文件路径或 quickfix 清单文件（或 --list / --drop）",
        "en": "Error: provide a source file or quickfix list file (or use --list / --drop)",
    },
    "cli.diag.file_missing": {
        "zh": "错误: 文件不存在: {path}",
        "en": "Error: file does not exist: {path}",
    },
    "cli.diag.no_records": {
        "zh": "{rel} 尚无评审记录（尚未构建？先执行 nmr rebuild）",
        "en": "{rel} has no build diagnostics yet (not built? Run 'nmr rebuild' first)",
    },
    "cli.diag.record_count": {
        "zh": "-- {count} 条记录  ({path})",
        "en": "-- {count} record(s)  ({path})",
    },
    "cli.diag.not_in_watched": {
        "zh": "错误: 文件不在任何监控目录内: {path}",
        "en": "Error: file is not inside any watched directory: {path}",
    },
    "cli.check.bad_scope": {
        "zh": "错误: 不支持的检查范围: {scope}",
        "en": "Error: unsupported check scope: {scope}",
    },
    "cli.check.stdin_with_file": {
        "zh": "错误: 使用 --stdin 时不能同时提供文件路径",
        "en": "Error: cannot specify a file path together with --stdin",
    },
    "cli.check.stdin_need_fmt": {
        "zh": "错误: 使用 --stdin 时必须通过 --format 指定输入格式（md/rst/mermaid/math）",
        "en": "Error: --stdin requires an explicit --format (md/rst/mermaid/math)",
    },
    "cli.check.bad_fmt": {
        "zh": "错误: 不支持的输入格式: {fmt}",
        "en": "Error: unsupported input format: {fmt}",
    },
    "cli.check.need_input": {
        "zh": "错误: 请提供要检查的文件路径，或使用 --stdin 从标准输入读取",
        "en": "Error: provide a file path to check, or use --stdin",
    },
    "cli.check.ok": {
        "zh": "OK: {source} 没有检测到渲染语法问题",
        "en": "OK: {source} has no renderer syntax issues",
    },

    # ---- Subparser Help Texts ----
    "cli.help.start": {
        "zh": "启动后台 daemon",
        "en": "Start background daemon",
    },
    "cli.help.start.port": {
        "zh": "TCP 端口（默认 19832；--restart 时默认沿用当前 daemon）",
        "en": "TCP port (default 19832; keeps current daemon port on --restart)",
    },
    "cli.help.start.web_port": {
        "zh": "Web UI 端口（默认 19833；--restart 时默认沿用当前 daemon）",
        "en": "Web UI port (default 19833; keeps current daemon port on --restart)",
    },
    "cli.help.start.restart": {
        "zh": "先停止当前 daemon，再用相同端口启动新实例",
        "en": "Stop running daemon first and start a fresh instance",
    },
    "cli.help.stop": {
        "zh": "停止后台 daemon",
        "en": "Stop background daemon",
    },
    "cli.help.launch": {
        "zh": "启动 daemon 并打开 Web UI",
        "en": "Start daemon if needed and open Web UI",
    },
    "cli.help.desktop": {
        "zh": "安装/卸载 Windows 桌面集成（图标、右键菜单、用户 PATH）",
        "en": "Install/uninstall Windows desktop integration (shortcut, context menu, user PATH)",
    },
    "cli.help.desktop.install": {
        "zh": "安装桌面集成功能（默认全部）",
        "en": "Install desktop integration features (default: all)",
    },
    "cli.help.desktop.install_features": {
        "zh": "要安装的功能：all、icon、context-menu、path，可逗号分隔",
        "en": "Features to install: all, icon, context-menu, path, startup (comma-separated)",
    },
    "cli.help.dry_run": {
        "zh": "只显示将要执行的操作",
        "en": "Preview actions without modifying the system",
    },
    "cli.help.desktop.force_install": {
        "zh": "覆盖同名的非 NoteManager 项",
        "en": "Overwrite existing items not created by NoteManager",
    },
    "cli.help.desktop.uninstall": {
        "zh": "卸载桌面集成功能（默认全部）",
        "en": "Uninstall desktop integration features (default: all)",
    },
    "cli.help.desktop.uninstall_features": {
        "zh": "要卸载的功能：all、icon、context-menu、path，可逗号分隔",
        "en": "Features to uninstall: all, icon, context-menu, path, startup (comma-separated)",
    },
    "cli.help.desktop.yes": {
        "zh": "不询问，直接卸载",
        "en": "Skip confirmation prompt and uninstall directly",
    },
    "cli.help.desktop.force_uninstall": {
        "zh": "删除同名的非 NoteManager 项",
        "en": "Also remove items created by other installations or programs",
    },
    "cli.help.desktop.status": {
        "zh": "查看桌面集成安装状态",
        "en": "Show desktop integration installation status",
    },
    "cli.help.json": {
        "zh": "以 JSON 输出",
        "en": "Output in JSON format",
    },
    "cli.help.desktop.icon": {
        "zh": "导出多尺寸吉祥物图标",
        "en": "Export multi-size mascot .ico file",
    },
    "cli.help.desktop.icon_output": {
        "zh": "输出路径（默认当前目录 notemanager.ico）",
        "en": "Output path (default: ./notemanager.ico)",
    },
    "cli.help.skill": {
        "zh": "安装/卸载随包的 Agent Skill：refer-to-code（位置清单格式）+ nmr（展示、自检、nmr diag）",
        "en": "Install/uninstall bundled Agent Skills: refer-to-code (quickfix list spec) + nmr (view, check, diag)",
    },
    "cli.help.skill.install": {
        "zh": "复制到 ~/.agents/skills/<name>",
        "en": "Copy bundled skills to ~/.agents/skills/<name>",
    },
    "cli.help.skill.project": {
        "zh": "装到当前仓库的 .agents/skills/（找不到仓库就用当前目录）",
        "en": "Install into current repository .agents/skills/ (falls back to current directory)",
    },
    "cli.help.skill.dir": {
        "zh": "装到指定目录（skills 根目录）",
        "en": "Install into specified skills root directory",
    },
    "cli.help.skill.quiet": {
        "zh": "不打印各 agent 位置提示",
        "en": "Suppress agent skill directory hints",
    },
    "cli.help.skill.uninstall": {
        "zh": "删除已安装的随包 skill 目录",
        "en": "Remove installed bundled skill directories",
    },
    "cli.help.skill.uninstall_dir": {
        "zh": "只删指定 skills 根目录下的",
        "en": "Only remove skills under the specified skills root directory",
    },
    "cli.help.skill.status": {
        "zh": "查看安装状态",
        "en": "Show skill installation status",
    },
    "cli.help.status": {
        "zh": "查看 daemon、项目与 Web 页面状态",
        "en": "Show daemon, watched projects, and Web window status",
    },
    "cli.help.status.json": {
        "zh": "以 JSON 输出完整状态",
        "en": "Output full status as JSON",
    },
    "cli.help.add": {
        "zh": "添加目录到监控",
        "en": "Add a directory to watched projects",
    },
    "cli.help.add.dir": {
        "zh": "要监控的目录路径",
        "en": "Directory path to watch",
    },
    "cli.help.add.port": {
        "zh": "TCP 端口",
        "en": "TCP port",
    },
    "cli.help.add.web_port": {
        "zh": "Web UI 端口",
        "en": "Web UI port",
    },
    "cli.help.reload": {
        "zh": "重读配置文件并套用（即时项生效，启动参数提示重启）",
        "en": "Reload config.json (applies live settings immediately; flags startup settings requiring restart)",
    },
    "cli.help.remove": {
        "zh": "移除目录监控",
        "en": "Stop watching a directory",
    },
    "cli.help.remove.dir": {
        "zh": "要移除的目录路径",
        "en": "Directory path to remove",
    },
    "cli.help.list": {
        "zh": "列出所有监控中的目录",
        "en": "List all watched directories",
    },
    "cli.help.rebuild": {
        "zh": "兜底重建（监控看不到的变化：样式/脚本/模板、停机期间的编辑等）；--full 强制整工程重建",
        "en": "Catch-up rebuild for missed changes (renderer updates, edits while stopped); --full forces full rebuild",
    },
    "cli.help.rebuild.project": {
        "zh": "仅重建指定工程（编号或目录名）；省略则重建全部监控目录",
        "en": "Rebuild only the specified project (index or name); omit to rebuild all watched projects",
    },
    "cli.help.rebuild.full": {
        "zh": "整工程重建（所有页面重新渲染）。默认只重做新增/修改/删除的文件，变化太多或渲染器、模板、样式变过时才自动退回整工程重建",
        "en": "Force full project rebuild (re-render all pages). By default only changed files are updated unless assets/templates changed",
    },
    "cli.help.export": {
        "zh": "导出手机本地管家用 .html.zip（仅阅读与离线索引查找，不含编辑与 grep）",
        "en": "Export standalone offline .html.zip bundle for mobile/offline reading and search",
    },
    "cli.help.export.project": {
        "zh": "指定工程（编号或目录名）；省略则用默认工程或列表第 0 项",
        "en": "Target project (index or name); defaults to default project or index 0",
    },
    "cli.help.export.output": {
        "zh": "输出 zip 路径；默认当前目录下 <工程目录名>.html.zip",
        "en": "Output zip path (default: ./<project-name>.html.zip)",
    },
    "cli.help.convert": {
        "zh": "把一篇笔记转成 md 或 rst（图片随 zip 打包；:nmr convert 在页面命令栏同样可用）",
        "en": "Convert a note to Markdown or reST (bundles images into zip; also available as ':nmr convert' in WebUI)",
    },
    "cli.help.convert.note": {
        "zh": "要转换的笔记路径（.rst 或 .md）",
        "en": "Source note path (.rst or .md)",
    },
    "cli.help.convert.to": {
        "zh": "目标格式",
        "en": "Target format",
    },
    "cli.help.convert.output": {
        "zh": "产物路径：默认当前目录下 <笔记名>.<格式>.zip；--dir 时是目录",
        "en": "Output path (default: ./<stem>.<fmt>.zip, or directory with --dir)",
    },
    "cli.help.convert.dir": {
        "zh": "直接写出目录，不打包 zip",
        "en": "Write output to a directory instead of a .zip archive",
    },
    "cli.help.convert.links": {
        "zh": "跨笔记链接的说明放哪：foot（文末一段，默认）或 inline（每处行内标注）",
        "en": "Where to explain cross-note links: foot (endnote paragraph, default) or inline",
    },
    "cli.help.convert.keep_docinfo": {
        "zh": "保留文档信息头（默认删除）",
        "en": "Keep document metadata header (stripped by default)",
    },
    "cli.help.convert.static_images": {
        "zh": "动态图和标注图怎么输出：auto（默认，mermaid 画成 SVG、标注图光栅化成 PNG）、png / svg（指定图片格式）、off（保持原样：mermaid 代码块、合并 SVG）",
        "en": "How to export diagrams & annotations: auto (default: Mermaid->SVG, annotations->PNG), png, svg, or off",
    },
    "cli.help.convert.downloads": {
        "zh": "没给 -o 时把产物放到下载目录（页面命令栏 :nmr convert %% 会自动带上），而不是当前目录",
        "en": "Place output in system Downloads folder when -o is omitted",
    },
    "cli.help.convert.project": {
        "zh": "笔记所在工程（编号或目录）；省略则按配置的工程目录自动判断",
        "en": "Owning project (index or path); auto-detected from watched directories when omitted",
    },
    "cli.help.search": {
        "zh": "由 nmrd 搜索笔记（默认同时在终端与 WebUI 显示结果，可用 -c/-w 指定单端）",
        "en": "Search notes via nmrd (shows results in both terminal and WebUI by default; use -c/-w for one side)",
    },
    "cli.help.search.query": {
        "zh": "搜索关键词（正则）；grep: 为源文件逐行全文搜索，chapter:/label:/dtag:/fn: 等为分类映射搜索",
        "en": "Search regex; prefix grep: for line-by-line source search, chapter:/label:/dtag:/fn: for scoped search",
    },
    "cli.help.search.cli": {
        "zh": "仅在终端输出搜索结果，不操作 WebUI 浏览器窗口",
        "en": "Print search results in terminal only without touching WebUI browser windows",
    },
    "cli.help.search.web": {
        "zh": "仅在 WebUI 浏览器窗口中展示/跳转搜索结果，不在终端逐行打印匹配列表",
        "en": "Show/navigate search results in WebUI only without printing match lines in terminal",
    },
    "cli.help.project_opt": {
        "zh": "指定工程 (编号或目录名)",
        "en": "Target project (index or directory name)",
    },
    "cli.help.win_id": {
        "zh": "发送到指定在线窗口 id（可用唯一前缀；不存在或无响应时报错）",
        "en": "Send to specific online window id (unique prefix accepted; errors if offline/missing)",
    },
    "cli.help.search.new": {
        "zh": "在新窗口中打开搜索结果；可跟自定义窗口 id，已存在则直接复用该窗口；可计数窗口达到 max_windows 上限时复用最旧窗口并换成该 id",
        "en": "Open search results in a new window (optional custom ID; reuses existing ID or oldest counted window at max_windows)",
    },
    "cli.help.searche": {
        "zh": "搜索并交互选择后进入目录或编辑",
        "en": "Search and interactively pick a result to open in $EDITOR",
    },
    "cli.help.searche.query": {
        "zh": "搜索关键词（正则）；grep: 为当前工程正文块全局搜索",
        "en": "Search regex; prefix grep: for full-text body search",
    },
    "cli.help.view": {
        "zh": "在 Web UI 查看指定 md/rst/txt 文件或源码文件（可用 文件#L11-28 定位行/范围）",
        "en": "Open a md/rst/txt note or code file in Web UI (supports file#L11-28 line range)",
    },
    "cli.help.view.file": {
        "zh": "要查看的 md/rst/txt 文件路径",
        "en": "File path to open",
    },
    "cli.help.view.temp": {
        "zh": "即使文件属于已监控工程，也强制使用临时单文件页渲染",
        "en": "Force temporary single-file rendering even if file belongs to a watched project",
    },
    "cli.help.view.new": {
        "zh": "在新窗口中打开；可跟自定义窗口 id，已存在则直接复用该窗口；可计数窗口达到 max_windows 上限时复用最旧窗口并换成该 id",
        "en": "Open in a new window (optional custom ID; reuses existing ID or oldest counted window at max_windows)",
    },
    "cli.help.check": {
        "zh": "检查文件或标准输入中的渲染语法问题",
        "en": "Check a file or stdin for renderer-visible syntax issues",
    },
    "cli.help.check.file": {
        "zh": "要检查的文件路径（md/rst）。若使用 --stdin 可省略",
        "en": "File path to check (md/rst); omit when using --stdin",
    },
    "cli.help.check.stdin": {
        "zh": "从标准输入读取内容进行检查",
        "en": "Read content from standard input",
    },
    "cli.help.check.format": {
        "zh": "输入格式：auto(仅文件)、md、rst、mermaid(纯 mermaid 文本)、math(纯数学片段)",
        "en": "Input format: auto (file only), md, rst, mermaid (raw diagram), math (raw LaTeX math)",
    },
    "cli.help.check.only": {
        "zh": "检查范围：all(默认)、math(仅数学)、mermaid(仅 mermaid)。仅对 md 输入生效。",
        "en": "Check scope: all (default), math, or mermaid (applies to Markdown input only)",
    },
    "cli.help.diag": {
        "zh": "诊断：打印源文件的构建期记录；quickfix 清单则注册为临时列表并在 Web UI 打开",
        "en": "Print build diagnostics for a note, or register & open a quickfix location list in Web UI",
    },
    "cli.help.diag.file": {
        "zh": "源文件路径（md/rst，打印其构建期记录）或 quickfix 清单文件（注册为临时列表并打开）",
        "en": "Source note path (md/rst) or quickfix list file",
    },
    "cli.help.diag.list": {
        "zh": "列出当前的临时 quickfix 列表",
        "en": "List active ad-hoc quickfix lists",
    },
    "cli.help.diag.drop": {
        "zh": "丢弃一个临时 quickfix 列表",
        "en": "Drop an ad-hoc quickfix list by ID",
    },
    "cli.help.diag.level": {
        "zh": "只显示某一级别",
        "en": "Filter diagnostics by severity level",
    },
    "cli.help.diag.no_open": {
        "zh": "注册后不在 Web UI 中打开页面",
        "en": "Register quickfix list without opening Web UI",
    },
    "cli.help.temp": {
        "zh": "查看或清理临时页面记录（只删记录，不删源文件）",
        "en": "List or clean temporary page records (never deletes user source files)",
    },
    "cli.help.temp.list": {
        "zh": "列出临时页面记录",
        "en": "List temporary page records",
    },
    "cli.help.temp.clean": {
        "zh": "清理源文件已不存在的记录",
        "en": "Remove records whose source files no longer exist",
    },
    "cli.help.temp.clear": {
        "zh": "清空临时记录（正在打开的会跳过）",
        "en": "Clear all temporary records (skips currently open ones)",
    },
    "cli.help.temp.delete": {
        "zh": "按 pattern 删除记录（* 表示全部，建议加引号）",
        "en": "Delete records matching pattern ('*' for all; quote in shell)",
    },
    "cli.help.temp.pattern": {
        "zh": "匹配源路径、标题或唯一键；* 为全部",
        "en": "Pattern matching source path, title, or key ('*' for all)",
    },
    "cli.help.set_default_project": {
        "zh": "查看或设置默认工程（工程编号、目录名或路径；省略则查看）",
        "en": "Show or set default project (index, directory name, or path; omit to show)",
    },
    "cli.help.set_default_project.arg": {
        "zh": "工程编号、目录名或路径 (省略则查看当前默认)",
        "en": "Project index, directory name, or path (omit to show current default)",
    },
    "cli.help.set_default_window": {
        "zh": "查看或设置默认窗口：view/search 不带 --id 时的目标（窗口 id 或唯一前缀；省略则查看）",
        "en": "Show or set default window targeted by view/search when --id is omitted",
    },
    "cli.help.set_default_window.arg": {
        "zh": "窗口 id（可用唯一前缀）；省略则查看当前默认窗口与窗口列表",
        "en": "Window id (unique prefix accepted); omit to show current default and window list",
    },

    # ---- Skill Installer (cli + skill_install.py) ----
    "skill.cli.updated": {
        "zh": "已更新 {name} skill: {path}",
        "en": "Updated {name} skill: {path}",
    },
    "skill.cli.installed": {
        "zh": "已安装 {name} skill: {path}",
        "en": "Installed {name} skill: {path}",
    },
    "skill.cli.removed": {
        "zh": "已删除: {path}",
        "en": "Removed: {path}",
    },
    "skill.cli.none_found": {
        "zh": "没有找到已安装的 skill。",
        "en": "No installed skills found.",
    },
    "skill.cli.bundled": {
        "zh": "包内 {name} skill: {path}",
        "en": "Bundled {name} skill: {path}",
    },
    "skill.cli.not_installed": {
        "zh": "未安装到任何 agent skills 目录。",
        "en": "Not installed in any agent skills directory.",
    },
    "skill.cli.present": {
        "zh": "存在  {path}",
        "en": "present  {path}",
    },
    "skill.cli.missing": {
        "zh": "缺失  {path}",
        "en": "missing  {path}",
    },
    "skill.err.missing_bundled": {
        "zh": "安装包里缺少 skill: {src}",
        "en": "Bundled skill missing in package: {src}",
    },
    "skill.err.foreign_exists": {
        "zh": "{target} 已存在且看起来不是 {name} 的 skill（SKILL.md 没有 name: {name}），不覆盖；请先手动处理该目录",
        "en": "{target} already exists and does not look like the {name} skill (missing 'name: {name}' in SKILL.md); refusing to overwrite",
    },
    "skill.dry_run.copy": {
        "zh": "[dry-run] 将复制 {src} -> {target}",
        "en": "[dry-run] Would copy {src} -> {target}",
    },
    "skill.skip_foreign": {
        "zh": "跳过 {target}：不是 nmr 安装的 skill。",
        "en": "Skipping {target}: not an nmr-installed skill.",
    },
    "skill.dry_run.remove": {
        "zh": "[dry-run] 将删除 {target}",
        "en": "[dry-run] Would remove {target}",
    },
    "skill.legacy.nmr_check_why": {
        "zh": "nmr check 自检已并入 nmr skill（§3）",
        "en": "'nmr check' self-check has been merged into the 'nmr' skill (§3)",
    },
    "skill.legacy.overlap_hint": {
        "zh": "提示：{path} 与随包 skill 重叠（{why}），建议删除以免触发冲突。",
        "en": "Hint: {path} overlaps with bundled skills ({why}); consider removing it to avoid conflicts.",
    },
    "skill.agent_hints.block": {
        "zh": (
            "提示：.agents/skills 是 Agent Skills 的通用位置，不同 agent 可能要求的位置不同：\n"
            "  pi            ~/.agents/skills 或 项目/.agents/skills（本次安装位置即可）\n"
            "  Claude Code   ~/.claude/skills/（可建符号链接或复制到那里）\n"
            "  Codex         ~/.codex/skills/ 或在 AGENTS.md 里写明 skill 路径\n"
            "  其他 agent    查其文档中的 skills 目录，把本目录复制/链接过去即可"
        ),
        "en": (
            "Hint: .agents/skills is the standard Agent Skills location; other agents may look elsewhere:\n"
            "  pi            ~/.agents/skills or <repo>/.agents/skills (ready as installed)\n"
            "  Claude Code   ~/.claude/skills/ (symlink or copy there)\n"
            "  Codex         ~/.codex/skills/ or reference the skill path in AGENTS.md\n"
            "  Other agents  check their docs for the skills directory and copy/symlink there"
        ),
    },

    # ---- Windows Desktop Integration (desktop.py) ----
    "desktop.log.corrupt_manifest": {
        "zh": "忽略损坏的安装清单: {path}",
        "en": "Ignoring corrupted installation manifest: {path}",
    },
    "desktop.err.unknown_feature": {
        "zh": "未知功能: {name}（可用: all, {known}）",
        "en": "Unknown feature: {name} (available: all, {known})",
    },
    "desktop.err.no_features": {
        "zh": "没有指定任何桌面集成功能",
        "en": "No desktop integration features specified",
    },
    "desktop.err.windows_only": {
        "zh": "desktop 命令目前仅支持 Windows",
        "en": "The 'desktop' command is currently supported on Windows only",
    },
    "desktop.msg.windows_only": {
        "zh": "desktop 命令目前仅支持 Windows。",
        "en": "The 'desktop' command is currently supported on Windows only.",
    },
    "desktop.err.icon_missing": {
        "zh": "找不到内置图标: {path}",
        "en": "Bundled icon not found: {path}",
    },
    "desktop.err.icon_read": {
        "zh": "读取内置图标失败: {err}",
        "en": "Failed to read bundled icon: {err}",
    },
    "desktop.err.icon_format": {
        "zh": "内置图标格式无效: {path}",
        "en": "Invalid bundled icon format: {path}",
    },
    "desktop.err.icon_write": {
        "zh": "写入图标失败: {err}",
        "en": "Failed to write icon: {err}",
    },
    "desktop.err.icon_write_cli": {
        "zh": "错误: 写入图标失败: {err}",
        "en": "Error: failed to write icon: {err}",
    },
    "desktop.msg.icon_exported": {
        "zh": "已生成图标: {path}",
        "en": "Exported icon: {path}",
    },
    "desktop.err.no_python": {
        "zh": "找不到 Python 解释器，无法创建快捷方式",
        "en": "Python interpreter not found; cannot create shortcut",
    },
    "desktop.err.no_powershell": {
        "zh": "找不到 PowerShell，无法创建快捷方式",
        "en": "PowerShell not found; cannot create shortcut",
    },
    "desktop.err.ps_invoke": {
        "zh": "调用 PowerShell 失败: {err}",
        "en": "Failed to invoke PowerShell: {err}",
    },
    "desktop.err.ps_shortcut": {
        "zh": "PowerShell 创建快捷方式失败（退出码 {code}）",
        "en": "PowerShell failed to create shortcut (exit code {code})",
    },
    "desktop.hint.takeover_shortcut": {
        "zh": "提示: {shortcut} 原由另一份 NoteManager 安装创建（→ {target}），将改为指向当前安装。",
        "en": "Hint: {shortcut} was created by another NoteManager installation (→ {target}); updating to current installation.",
    },
    "desktop.err.foreign_shortcut": {
        "zh": "桌面已存在 {shortcut}，且看起来不是 NoteManager 创建的；请先备份/删除它，或加 --force",
        "en": "{shortcut} already exists and was not created by NoteManager; back it up/delete it first, or pass --force",
    },
    "desktop.msg.shortcut_backed_up": {
        "zh": "已备份原有快捷方式: {backup}",
        "en": "Backed up existing shortcut: {backup}",
    },
    "desktop.shortcut.desc": {
        "zh": "{app} 本地笔记管理器",
        "en": "{app} Local Note Manager",
    },
    "desktop.err.shortcut_not_created": {
        "zh": "快捷方式没有创建成功: {shortcut}",
        "en": "Shortcut was not created: {shortcut}",
    },
    "desktop.err.cmd_write": {
        "zh": "写入启动入口失败: {err}",
        "en": "Failed to write launcher script: {err}",
    },
    "desktop.note.cmd_no_icon": {
        "zh": "PowerShell 不可用，图标无法应用到 .cmd 启动入口",
        "en": "PowerShell unavailable; custom icon cannot be applied to .cmd launcher",
    },
    "desktop.warn.delete_failed": {
        "zh": "警告: 无法删除 {path}: {err}",
        "en": "Warning: failed to delete {path}: {err}",
    },
    "desktop.skip.other_shortcut": {
        "zh": "跳过 {shortcut}：它由另一份 NoteManager 安装创建（→ {target}），未删除。",
        "en": "Skipping {shortcut}: created by another NoteManager installation (→ {target}), not removed.",
    },
    "desktop.skip.foreign_shortcut": {
        "zh": "保留不是 NoteManager 创建的快捷方式: {shortcut}",
        "en": "Keeping shortcut not created by NoteManager: {shortcut}",
    },
    "desktop.err.winreg_only": {
        "zh": "注册表操作仅支持 Windows",
        "en": "Registry operations are supported on Windows only",
    },
    "desktop.err.foreign_reg": {
        "zh": "注册表项已存在且不是 NoteManager 创建的: HKCU\\{key}；请先删除它，或加 --force",
        "en": "Registry key already exists and was not created by NoteManager: HKCU\\{key}; delete it first or pass --force",
    },
    "desktop.dry_run.install_menu": {
        "zh": "[dry-run] 将安装右键菜单: HKCU\\{key}",
        "en": "[dry-run] Would install context menu: HKCU\\{key}",
    },
    "desktop.menu.verb": {
        "zh": "在 NoteManager 中打开",
        "en": "Open in NoteManager",
    },
    "desktop.dry_run.skip_other_reg": {
        "zh": "[dry-run] 将跳过 HKCU\\{key}：它由另一份 NoteManager 安装创建。",
        "en": "[dry-run] Would skip HKCU\\{key}: created by another NoteManager installation.",
    },
    "desktop.skip.other_reg": {
        "zh": "跳过 HKCU\\{key}：它由另一份 NoteManager 安装创建，未删除。",
        "en": "Skipping HKCU\\{key}: created by another NoteManager installation, not removed.",
    },
    "desktop.dry_run.remove_menu": {
        "zh": "[dry-run] 将删除右键菜单: HKCU\\{key}",
        "en": "[dry-run] Would remove context menu: HKCU\\{key}",
    },
    "desktop.skip.foreign_reg": {
        "zh": "保留不是 NoteManager 创建的注册表项: HKCU\\{key}",
        "en": "Keeping registry key not created by NoteManager: HKCU\\{key}",
    },
    "desktop.err.read_path": {
        "zh": "读取当前用户 PATH 失败: {err}",
        "en": "Failed to read current user PATH: {err}",
    },
    "desktop.err.write_path": {
        "zh": "写入当前用户 PATH 失败: {err}",
        "en": "Failed to write current user PATH: {err}",
    },
    "desktop.hint.other_nmr_on_path": {
        "zh": "提示: PATH 里的 nmr 属于另一份安装（{path}），本安装不重复添加；要切换到本安装，请先在那份安装里执行 desktop uninstall --features path。",
        "en": "Hint: 'nmr' on PATH belongs to another installation ({path}); run 'desktop uninstall --features path' from that installation first to switch.",
    },
    "desktop.msg.nmr_on_path": {
        "zh": "nmr 已在 PATH 中: {path}",
        "en": "nmr is already on PATH: {path}",
    },
    "desktop.err.no_launcher": {
        "zh": "找不到 nmr 启动器，无法判断要加入 PATH 的目录；请从已安装的 nmr 命令运行，或跳过 path 功能",
        "en": "Cannot locate 'nmr' launcher to determine PATH directory; run from an installed 'nmr' command or skip the 'path' feature",
    },
    "desktop.msg.user_path_has": {
        "zh": "当前用户 PATH 已包含: {entry}",
        "en": "Current user PATH already contains: {entry}",
    },
    "desktop.err.path_too_long": {
        "zh": "当前用户 PATH 过长，为避免截断/破坏环境变量，已拒绝修改；请手动把以下目录加入 PATH: {entry}",
        "en": "Current user PATH is too long; refusing to modify to avoid truncation. Add manually: {entry}",
    },
    "desktop.dry_run.add_path": {
        "zh": "[dry-run] 将把以下目录加入当前用户 PATH: {entry}",
        "en": "[dry-run] Would add to current user PATH: {entry}",
    },
    "desktop.msg.added_path": {
        "zh": "已将以下目录加入当前用户 PATH: {entry}",
        "en": "Added to current user PATH: {entry}",
    },
    "desktop.msg.reopen_terminal": {
        "zh": "新开的终端会生效；已经打开的终端需要重新打开。",
        "en": "New terminals will pick up the change; reopen existing terminals.",
    },
    "desktop.dry_run.remove_path": {
        "zh": "[dry-run] 将从当前用户 PATH 移除: {entry}",
        "en": "[dry-run] Would remove from current user PATH: {entry}",
    },
    "desktop.msg.removed_path": {
        "zh": "已从当前用户 PATH 移除: {entry}",
        "en": "Removed from current user PATH: {entry}",
    },
    "desktop.dry_run.use_icon": {
        "zh": "[dry-run] 将使用图标: {icon}",
        "en": "[dry-run] Would use icon: {icon}",
    },
    "desktop.dry_run.create_shortcut": {
        "zh": "[dry-run] 将创建快捷方式: {path}",
        "en": "[dry-run] Would create shortcut: {path}",
    },
    "desktop.warn.prefix": {
        "zh": "警告: {err}",
        "en": "Warning: {err}",
    },
    "desktop.warn.fallback_cmd": {
        "zh": "回退为 .cmd 启动入口（没有自定义图标）。",
        "en": "Falling back to .cmd launcher (without custom icon).",
    },
    "desktop.msg.removed_legacy_cmd": {
        "zh": "已移除旧的启动入口: {path}",
        "en": "Removed legacy .cmd launcher: {path}",
    },
    "desktop.msg.installed_launcher": {
        "zh": "已安装桌面启动入口: {path}",
        "en": "Installed desktop launcher: {path}",
    },
    "desktop.dry_run.create_startup": {
        "zh": "[dry-run] 将创建登录自启快捷方式: {path}",
        "en": "[dry-run] Would create sign-in startup shortcut: {path}",
    },
    "desktop.dry_run.skip_other_startup": {
        "zh": "[dry-run] 将跳过登录自启快捷方式（另一份安装的）: {path}",
        "en": "[dry-run] Would skip startup shortcut (owned by another installation): {path}",
    },
    "desktop.dry_run.remove_startup": {
        "zh": "[dry-run] 将删除登录自启快捷方式: {path}",
        "en": "[dry-run] Would remove sign-in startup shortcut: {path}",
    },
    "desktop.skip.other_startup": {
        "zh": "跳过 {path}：它由另一份 NoteManager 安装创建，未删除。",
        "en": "Skipping {path}: created by another NoteManager installation, not removed.",
    },
    "desktop.skip.foreign_startup": {
        "zh": "跳过 {path}：看起来不是 NoteManager 创建的。",
        "en": "Skipping {path}: does not appear to be created by NoteManager.",
    },
    "desktop.msg.no_startup": {
        "zh": "没有找到登录自启快捷方式。",
        "en": "No sign-in startup shortcut found.",
    },
    "desktop.dry_run.skip_other_shortcut": {
        "zh": "[dry-run] 将跳过快捷方式（另一份安装的）: {path}",
        "en": "[dry-run] Would skip shortcut (owned by another installation): {path}",
    },
    "desktop.dry_run.remove_shortcut": {
        "zh": "[dry-run] 将删除快捷方式: {path}",
        "en": "[dry-run] Would remove shortcut: {path}",
    },
    "desktop.dry_run.remove_legacy_cmd": {
        "zh": "[dry-run] 将删除旧启动入口: {path}",
        "en": "[dry-run] Would remove legacy launcher: {path}",
    },
    "desktop.msg.no_shortcut": {
        "zh": "没有找到 NoteManager 创建的快捷方式。",
        "en": "No shortcut created by NoteManager found.",
    },
    "desktop.msg.installed_menu": {
        "zh": "已安装资源管理器右键菜单（.md/.rst/.txt）。",
        "en": "Installed Explorer context menu (.md/.rst/.txt).",
    },
    "desktop.msg.win11_menu_hint": {
        "zh": "Windows 11 请在「显示更多选项」中查看。",
        "en": "On Windows 11, check under 'Show more options'.",
    },
    "desktop.dry_run.install_menu_summary": {
        "zh": "[dry-run] 将安装资源管理器右键菜单（.md/.rst/.txt）。",
        "en": "[dry-run] Would install Explorer context menu (.md/.rst/.txt).",
    },
    "desktop.msg.no_menu": {
        "zh": "没有找到 NoteManager 右键菜单项。",
        "en": "No NoteManager context menu entries found.",
    },
    "desktop.msg.path_not_removed": {
        "zh": "未移除 PATH: {reason}",
        "en": "PATH entry not removed: {reason}",
    },
    "desktop.hint.takeover_install": {
        "zh": "提示: 桌面集成当前指向另一份安装（{owner}），将改为指向当前安装（{current}）。",
        "en": "Hint: desktop integration currently points to another installation ({owner}); updating to current installation ({current}).",
    },
    "desktop.msg.dry_run_no_write": {
        "zh": "dry-run 完成，未写入系统。",
        "en": "dry-run completed; no changes written to system.",
    },
    "desktop.msg.nothing_installed": {
        "zh": "没有安装任何功能。",
        "en": "No features were installed.",
    },
    "desktop.msg.installed_list": {
        "zh": "已安装: {features}",
        "en": "Installed: {features}",
    },
    "desktop.prompt.uninstall": {
        "zh": "将卸载 NoteManager 桌面集成（{features}）。继续？[y/N] ",
        "en": "Uninstall NoteManager desktop integration ({features})? [y/N] ",
    },
    "desktop.err.noninteractive_yes": {
        "zh": "非交互环境，请加 --yes 确认卸载。",
        "en": "Non-interactive environment; pass --yes to confirm uninstallation.",
    },
    "desktop.msg.cancelled": {
        "zh": "已取消。",
        "en": "Cancelled.",
    },
    "desktop.msg.no_uninstall_features": {
        "zh": "没有指定要卸载的功能。",
        "en": "No features specified for uninstallation.",
    },
    "desktop.hint.foreign_force": {
        "zh": "提示: 桌面集成指向另一份安装（{owner}），--force 会连同属于它的项一起删除。",
        "en": "Hint: desktop integration points to another installation ({owner}); --force will remove its items as well.",
    },
    "desktop.hint.foreign_keep": {
        "zh": "提示: 桌面集成指向另一份安装（{owner}）；只移除属于当前安装（{current}）的项，其余保留。",
        "en": "Hint: desktop integration points to another installation ({owner}); only items owned by current installation ({current}) will be removed.",
    },
    "desktop.msg.dry_run_no_mod": {
        "zh": "dry-run 完成，未修改系统。",
        "en": "dry-run completed; system was not modified.",
    },
    "desktop.msg.uninstall_incomplete": {
        "zh": "卸载未完全完成，请查看上面的错误。",
        "en": "Uninstallation was incomplete; check the errors above.",
    },
    "desktop.msg.skipped_other": {
        "zh": "以下项属于另一份安装，未删除: {items}。要一并删除请加 --force。",
        "en": "Skipped items owned by another installation: {items}. Pass --force to remove them too.",
    },
    "desktop.msg.uninstall_done": {
        "zh": "卸载完成。",
        "en": "Uninstallation completed.",
    },
    "desktop.status.header": {
        "zh": "NoteManager 桌面集成（{version}）",
        "en": "NoteManager Desktop Integration ({version})",
    },
    "desktop.status.item_icon": {
        "zh": "快捷方式",
        "en": "Shortcut",
    },
    "desktop.status.item_menu": {
        "zh": "右键菜单",
        "en": "Context menu",
    },
    "desktop.status.item_startup": {
        "zh": "登录自启",
        "en": "Sign-in startup",
    },
    "desktop.status.item_path": {
        "zh": "用户 PATH",
        "en": "User PATH",
    },
    "desktop.status.owner_mine": {
        "zh": "  归属: 本安装",
        "en": "  Owner: current installation",
    },
    "desktop.status.owner_other": {
        "zh": "  归属: 另一份安装（{target}）",
        "en": "  Owner: another installation ({target})",
    },
    "desktop.status.owner_mixed": {
        "zh": "  归属: 混合——本安装: {mine}；另一份安装: {other}",
        "en": "  Owner: mixed — current: {mine}; another: {other}",
    },
    "desktop.status.line_other": {
        "zh": "  {name}: 由另一份安装创建{arrow}",
        "en": "  {name}: created by another installation{arrow}",
    },
    "desktop.status.line_foreign": {
        "zh": "  {name}: 存在，但不是 NoteManager 创建的",
        "en": "  {name}: exists, not created by NoteManager",
    },
    "desktop.status.installed": {
        "zh": "已安装",
        "en": "installed",
    },
    "desktop.status.not_installed": {
        "zh": "未安装",
        "en": "not installed",
    },
    "desktop.status.icon_lnk": {
        "zh": "  快捷方式: 已安装（.lnk）",
        "en": "  Shortcut: installed (.lnk)",
    },
    "desktop.status.icon_legacy_cmd": {
        "zh": "  快捷方式: 旧版 .cmd（运行 install 可升级为带图标的 .lnk）",
        "en": "  Shortcut: legacy .cmd (run 'install' to upgrade to .lnk with icon)",
    },
    "desktop.status.menu_other": {
        "zh": "  右键菜单: 由另一份安装创建 → {exe}",
        "en": "  Context menu: created by another installation → {exe}",
    },
    "desktop.status.menu_line": {
        "zh": "  右键菜单: {state}{exts}",
        "en": "  Context menu: {state}{exts}",
    },
    "desktop.status.menu_missing": {
        "zh": "    缺少: {missing}",
        "en": "    Missing: {missing}",
    },
    "desktop.status.whose_other": {
        "zh": "（另一份安装的）",
        "en": " (owned by another installation)",
    },
    "desktop.status.path_line": {
        "zh": "  用户 PATH: {state} {entry}{whose}",
        "en": "  User PATH: {state} {entry}{whose}",
    },
    "desktop.status.path_included": {
        "zh": "已包含",
        "en": "contains",
    },
    "desktop.status.path_excluded": {
        "zh": "未包含",
        "en": "does not contain",
    },
    "desktop.status.manifest": {
        "zh": "  安装清单: {path}",
        "en": "  Manifest: {path}",
    },
    "desktop.err.file_missing": {
        "zh": "文件不存在: {path}",
        "en": "File does not exist: {path}",
    },
    "desktop.err.unsupported_ext": {
        "zh": "仅支持 .md/.rst/.txt 文件",
        "en": "Only .md/.rst/.txt files are supported",
    },
    "desktop.err.daemon_timeout": {
        "zh": "NoteManager 后台启动超时。请运行 `nmr status` 或查看 {log} 排查。",
        "en": "NoteManager daemon startup timed out. Run 'nmr status' or check {log}.",
    },
    "desktop.err.daemon_connect": {
        "zh": "无法连接 NoteManager 后台: {err}",
        "en": "Cannot connect to NoteManager daemon: {err}",
    },
    "desktop.err.view_failed": {
        "zh": "查看请求失败",
        "en": "View request failed",
    },
    "desktop.err.invoke_windows_only": {
        "zh": "desktop invoke 仅支持 Windows",
        "en": "'desktop invoke' is supported on Windows only",
    },
    "desktop.err.unknown_verb": {
        "zh": "未知的右键动作: {action}",
        "en": "Unknown context-menu action: {action}",
    },
    "desktop.dlg.cannot_open": {
        "zh": "NoteManager 无法打开文件\n\n{path}\n\n{err}\n\n日志: {log}",
        "en": "NoteManager cannot open file\n\n{path}\n\n{err}\n\nLog: {log}",
    },
    "desktop.dlg.unexpected_err": {
        "zh": "NoteManager 发生意外错误\n\n{path}\n\n{err}\n\n日志: {log}",
        "en": "NoteManager encountered an unexpected error\n\n{path}\n\n{err}\n\nLog: {log}",
    },
    "desktop.hint.bare_command": {
        "zh": "提示: `nmr desktop` 等同于 `nmr desktop install --features icon`；完整安装请用 `nmr desktop install`。",
        "en": "Hint: 'nmr desktop' equals 'nmr desktop install --features icon'; use 'nmr desktop install' for full setup.",
    },
    "desktop.err.unknown_subcmd": {
        "zh": "未知 desktop 子命令: {action}",
        "en": "Unknown desktop subcommand: {action}",
    },
}
