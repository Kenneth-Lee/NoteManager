# WebUI 里运行 nmr 子命令（:nmr）

## 1. 目的

在页面任何视图的命令栏里直接跑 nmr 自己的子命令——`:nmr status`、`:nmr rebuild -p 0`、
`:nmr diag 清单.txt`、`:nmr view 文件.md`、`:nmr search 关键词`——不用切到终端。这是 nmr 风格
的入口，不是通用 shell：只认 `nmr`/`notemanager` 自己的命令，不解释管道和重定向。

## 2. 为什么是子进程

页面发的命令由 daemon 替它起一个**真正的** `python -m notemanager.cli …` 子进程，而不是在
daemon 进程内调 `cli.main()`：

- 进程内调用会经 socket 回连 daemon，命令服务虽是多线程的，但 API 线程此时可能持有 daemon
  的锁，嵌套调用同一把非可重入锁就死锁；子进程和用户在终端敲的完全一样，没有这个问题。
- 子进程 stdout/stderr 天然隔离，逐行读、经 SSE 推回发起的页面；进程内劫持 `sys.stdout` 是
  全局的，并发请求会串。
- 安装程序环境下 `sys.executable` 就是私有 Python，不依赖 PATH；Windows 下
  `PYTHONIOENCODING=utf-8`、`CREATE_NO_WINDOW`。

代价是进程启动一两百毫秒，可接受。

## 3. 流程

```
页面 :nmr status ──POST /api/cli {argv, client_id}──▶ daemon handle_cli
   daemon：validate_cli_argv（argv[0] ∈ {nmr, notemanager}，无 | ; > < && 独立词，无换行）
         → cwd = 发起页面所在工程目录（相对路径才对得上）
         → Popen([sys.executable, -m, notemanager.cli, *args], stdout=PIPE, stderr=STDOUT)
         → 读线程：每行 broadcaster.send_to(client_id, "cli_output", {job, line})
         → 结束：send_to(client_id, "cli_done", {job, code, killed})
页面：对话框显示标题（nmr status）、状态（运行中… / 退出码 N / 已终止 / 失败）、输出（自动滚到
     底部）、“终止”按钮（POST /api/cli_kill {job}：Windows taskkill /T /F，POSIX killpg）
```

- 输出可能比 `/api/cli` 的响应先到（Popen 之后读线程就开始推了），页面先攒着，拿到 job id 再回放。
- 每个任务留最近 400 行给页面重连后补看；只保留最近 20 个已结束任务。
- 跳转类命令（view/search/diag）沿用**默认页面**逻辑：和终端里敲一样，发给主页面；发起命令的
  页面不特殊处理。
- 自毁类命令（stop/remove/reload/desktop）执行前 `confirm`。`nmr stop` 之后页面变静态，
  再 `:nmr …` 会报连接失败——daemon 没了，这是预期。

## 4. 边界

- 不做任意 shell，不做 `:!git …`；那是另一个特性（外部命令白名单）。
- 关闭对话框不终止命令（有提示）；终止用按钮。
- AI 助手继续走 bash + nmr skill，这个入口是给人用的。
