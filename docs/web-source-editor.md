# Web 源码编辑器与粘贴截图（设计说明）

## 目标

- 在工程内通过 nmrd Web 打开的笔记页面中，将「源文件」页签从只读高亮升级为**可编辑**。
- **保存**后写回磁盘上的 `.md` / `.rst`，并触发与文件监控一致的**增量重建**，刷新「渲染」页签内容。
- 离开源文件时若有未保存修改，对话框提供「保存并退出」「不保存退出」「取消」三种选择。
- 在编辑器内 **粘贴剪贴板中的截图**（`image/png` 等）时，将图片保存到**当前源文件目录的 `_static/`**，并在光标处插入对应引用（Markdown / reST）。
- 工具栏提供「粘贴图片」（读取剪贴板）和「导入资源」（本地文件/URL）入口。
- Vim 键位偏好保存在浏览器本地，属于全局设置；临时渲染的只读页面也加载渲染页导航；
- 渲染页始终支持 `j`/`k`、`G`/`gg`、`/`、`?` 查找和 `n`/`N` 正反向重复查找，以及
  `2`/`3` 切源文件/诊断、`c` 回源文件、`d`/`f` 切侧边栏目录/结果、`s` 分屏、
  `e` 外部编辑、`u` 回当前目录，`:` 打开底部命令栏执行页面级命令（Tab 补全，
  分发优先走 Vim 命令注册表，无 Vim 状态时落回共享核心 `runEx`）；
  项目主页（无源码页签）支持 `j`/`k` 上下移动文件树、`h`/`l` 收起/展开目录并打开
  笔记、`Enter` 打开光标处笔记，`/` 聚焦侧边栏搜索框，搜索结果中同样 `j`/`k`/`l`
  导航、`d` 回目录树；`Ctrl-u`/`Ctrl-b`、`Ctrl-d`/`Ctrl-f` 等与浏览器冲突的快捷键仅在源文件 Vim 模式启用；
- 渲染页和诊断页共享阅读快捷键：`1` 渲染、`2` 源文件、`3` 诊断，
  `PageUp`/`PageDown` 翻页；
- 源文件高亮覆盖 reST 的 `|` 行块、`::` literal block、标题/角色/标签等；
- 源文件编辑器隐藏文件末尾换行产生的伪空行；
- 普通编辑模式复用行列标尺、`tw/sw/ai`、文本缩写、reST `Ctrl-J` 和
  「格式化选区」（`Ctrl/⌘+Alt+G`）；`Ctrl/⌘+Alt+,` 打开编辑设置；
- `gq` 支持段落、列表、引用/行块、literal block、Markdown pipe table 和简单 RST grid table；
  只有候选结果不同才显示并排预览选择框，`Ctrl/⌘+Alt+Shift+G` 强制打开；对话框用 `1`/`2`/`3` 选择方案，Enter 应用，Esc 取消；
- 输入超过 `tw` 时自动硬折行，代码、表格和 literal block 不自动重排；
- 源文件编辑器支持 `morning` / `afternoon` / `evening` 三种配色；
  Vim 命令模式支持 Tab 补全，`:colorscheme` 可切换配色；
- Vim 支持 `zf{motion}` 手工折叠、`{{{1` / `}}}` marker 折叠，以及按
  RST/Markdown 章节标题折叠；`zc` 需把光标放在标题行，使用
  `zo`/`zc`/`za`/`zM`/`zR` 操作；折叠不会因光标经过而自动展开；Vim `J` 合并两行时，连接处有中文则不插入空格；Vim 编辑器支持基础设置：`:set tw=80`、`:set sw=2`、`:set ai` / `:set noai`；
  可视模式选中文本后 `gq` 按 `tw` 折行，中文允许在字间断行，但宽度按 Vim 显示列计算（一个汉字两列）；支持 `:ab`/`:una` 缩写（`<CR>` 表示换行，`:una` 无参数清除全部）和 reST 标题下 `Ctrl-J` 扩展装饰线，源文件底部状态栏统一显示行列位置和全文字数（汉字逐字计数，英文按词计数，数字串算一词）；
- 文档页快捷键：`Ctrl/⌘+Alt+1/2/3` 切换渲染/源文件/诊断（源文件兼容 `Ctrl/⌘+Alt+C`），`Ctrl/⌘+Alt+S` 切换分屏，`Ctrl/⌘+Alt+E` 请求外部编辑器；无源码的页面（如工程首页）不渲染这些页签和分屏按钮，快捷键相应无效。
- 「重命名」修改当前源文件名并重建 HTML/索引；不会自动改写正文里的旧链接，引用旧路径时需要手动调整。
- 进入分屏后会自动聚焦源码编辑器，可以直接开始输入。
- **视图切换保持位置**（位置主控约定：进入分屏编辑器主导、渲染跟随编辑器；退出分屏渲染对齐编辑器退出位置；非分屏切换后一视图对齐前一视图）：渲染↔源文件页签切换（含渲染侧 Vim `c`、源码侧 Vim `:q`、快捷键）、进入/退出分屏时，以「源码行号」为桥梁把当前位置带到另一侧：
  渲染→源文件把光标与滚动落到渲染面板顶部所在章节对应的源码行；源文件→渲染滚到源码顶部行对应的标题
  （标题间按比例插值）；进入分屏以当前可见侧为基准对齐另一侧（光标随之落到基准行，因分屏会聚焦编辑器）；
  退出分屏后始终回到「渲染」页签并停在源码当前位置。映射靠构建期生成的 `#nm-heading-map`
  （标题 id → 源码行），无标题文档退回按滚动比例对齐。粒度为标题级，段落内精确对齐需要块级行号锚点（未做）。
- 临时渲染页和内置帮助页的源文件页签使用只读 CodeMirror，Vim 移动和查找仍然可用，
  但不能修改内容，编辑请使用「外部编辑」；状态栏与工程内编辑器一致，只有只读
  文件多一个 `ro` 标记，行列位置和全文字数使用同一套统计；页面级 Vim 命令
  （`:help`、`:q`、`:split`、`:sync`、临时页的 `:external`）与工程页同源可用。

## 约束与假设

- nmrd 的 HTTP 服务绑定 **`127.0.0.1`**，仅本机访问；不单独实现登录，依赖操作系统对本机端口的访问控制。
- 仅对**已纳入监控的工程**中、通过正常构建生成的页面开启编辑；**临时预览**（`/temp/...`，源路径为绝对路径）**不开启**写盘能力。
- 写入路径必须解析后仍位于该工程根目录之下，禁止 `..` 穿越。

## 架构

| 层级 | 职责 |
|------|------|
| 浏览器 | CodeMirror 5 编辑区；`paste` 拦截图片 → `multipart/form-data` 上传；保存 → `POST /api/save_source` JSON。 |
| `web.py` | 路由：`/api/save_source`、`/api/paste_image`；解析 multipart；调用 daemon。 |
| `daemon` | 校验工程索引与相对路径；写文件；调用 `builder.update_file` 触发重建。 |

保存成功后由前端 **`location.reload()`** 刷新整页，使「渲染」与侧栏索引与最新静态资源一致（实现简单，与现有 `build_complete` 行为兼容）。

从「渲染」切到「源文件」时，编辑器在先前为 `display:none` 的容器中初始化会导致布局宽度为 0，需在页签可见后调用 **`refresh()`**（见 `nm-editor.js` 的 `IntersectionObserver` 与页签点击回调）。离开「源文件」前往「渲染/诊断」且未保存时，应 **`confirm`** 以免误丢编辑。粘贴图片成功后除写入源码目录外，会 **`_copy_project_assets`** 同步到 `.NoteManager/html/`，便于保存前相对路径已指向磁盘上存在的文件；仍须 **保存源码** 后整页刷新，渲染区才会出现 `<img>`。

## 编辑器选型（轻量、无打包）

- 采用 **CodeMirror 5**（UMD 单文件 + mode 脚本），与现有 **KaTeX / highlight.js** 一样放入 `notemanager/renderer/assets/`，由 `builder._copy_static_assets` 复制到各工程 `_static/`。
- **未采用 CodeMirror 6**：其以 ESM 为主，在「无 bundler、纯静态 HTML」下集成成本更高。
- **Markdown**：`mode/markdown` + 依赖的 `mode/xml`。
- **reStructuredText**：无官方 CM5 高亮 mode，使用**无 mode** 的纯文本编辑（仍保留行号、主题、粘贴逻辑）。

主题选用 **dracula**，与原有深色「源文件」面板风格接近。

**Vim 键位（可选）**：通过工具栏「Vim 键位」复选框启用 CodeMirror 5 自带的 `keymap/vim` 子集（非完整 Neovim）；**默认关闭**，勾选后在本机 `localStorage` 记住偏好。依赖 `addon/dialog`、`addon/search/searchcursor` 等脚本，与主编辑器脚本一并由 `_static` 提供。启用 Vim 后约定：`:w` / `:write` 只写盘并留在源文件页签；`:q` / `:quit` 切到「渲染」并退出分屏，若有未保存修改会先确认；`:wq` / `:x` 保存后退出分屏。

Vim 模式提供与工具栏对应的命令：`:new`（新建笔记）、`:paste` / `:img`（粘贴图片）、`:import`（导入资源）、`:ref`（引用资源）、`:object` / `:editobject`（自动识别表格/公式，否则选择新建）、`:table`（编辑/插入表格）、`:mermaid`（编辑/插入 Mermaid）、`:math` / `:formula`（编辑/插入公式）、`:delete`（删除当前笔记）、`:rename` / `:mv`（重命名当前笔记）、`:external` / `:ext`（外部编辑器）、`:split`（分屏）、`:sync`（同步滚动）、`:help` / `:vimhelp`（打开内置帮助工程；可带主题搜索）。

## API 设计

### `POST /api/save_source`

`Content-Type: application/json`

```json
{
  "project": 0,
  "source_rel_path": "notes/foo.md",
  "content": "……全文……"
}
```

- `project`：与 URL `/p/{project}/...` 一致。
- `source_rel_path`：相对工程根的正斜杠路径，后缀须为 `.md` 或 `.rst`。

成功：`{"ok": true}`；失败：`{"ok": false, "error": "…"}`。

### `POST /api/paste_image`

`Content-Type: multipart/form-data`

字段：

- `project`：字符串或数字，工程索引。
- `source_rel_path`：当前正在编辑的源文件相对路径（用于确定**保存目录** = 该文件所在目录）。
- `file`：二进制图片。

服务端根据 `Content-Type` 限制为 `image/png`、`image/jpeg`、`image/webp`、`image/gif`，大小上限（如 8MiB）。文件名采用 `nm-paste-{时间戳}-{随机}.{ext}`，避免覆盖。

响应示例：

```json
{
  "ok": true,
  "insert_markdown": "![](nm-paste-20260202-120000-a1b2c3d4.png)",
  "insert_rst": ".. image:: nm-paste-20260202-120000-a1b2c3d4.png"
}
```

插入串为**相对于源文件所在目录**的相对路径（POSIX），图片统一为 `_static/...`。

## 粘贴行为说明

- 仅当剪贴板项含 **`image/*`** 时拦截默认粘贴并上传；普通文本/代码粘贴仍走 CodeMirror 默认逻辑。
- 上传成功后**只插入引用行**，不自动调用「保存」：用户可继续编辑后一次保存，减少半成稿状态。
- 图片先落盘；若用户未保存源码，可能出现「磁盘上有图、文中未引用」的孤立文件，属可接受的简化行为。

## 与现有构建链的关系

- `update_file` 会执行 `_copy_project_assets`，故 `_static/` 下新生成的图片会复制到 `html/` 输出树，渲染页可引用。
- 「导入资源」支持本地文件和 HTTP(S) URL；非图片文件插入为普通链接，单文件最大 32 MB，HTML/JS/SVG 等类型会被拒绝。

## 未保存离开：页签切换与刷新/关闭

- 切换到「渲染 / 诊断」时由 **`confirm`** 拦截（捕获阶段）。
- **刷新、关闭标签页**由 **`beforeunload`** 提示（现代浏览器只显示通用文案，无法自定义句子）；有未保存修改时（`__nmDirty`）会触发。

## 保存耗时（瓶颈说明）

每次保存仍会执行 **`update_file` 的完整链路**：扫描工程、**全量** `extract_labels` / dtags / `.. index::`、为**每个**已生成 HTML 读盘并 **`build_index`**、写 `dtag_index`、更新首页与 `status.json` 等。工程越大，这部分越占时间。

Web 保存路径已设 **`refresh_static_assets=False`**，跳过每次把 **整个 `_static`（含 CodeMirror 等大目录）** 再拷入 `html`，通常能明显减少秒级等待；其余全量索引逻辑若需再缩短，需要增量索引等更大改造。

## 拷贝 `html` 目录离线浏览（无 `/p/…`）

承诺「整份 `html` 可拷走分享」时，页面 URL **不再是** `http://127.0.0.1:<端口>/p/<工程号>/...`，浏览器 **`pathname`** 无法匹配 `/p/\\d+/`。

`nm-editor.js` 在此情况下 **不初始化 CodeMirror**，隐藏保存工具栏，仅用内嵌 JSON 中的源码渲染 **`<pre>` 只读** 并显示简短说明；**不请求** `/api/save_source`，避免因 404/跨域产生未捕获异常。侧栏搜索等仍依赖 `_index/search_index.json` 的相对路径；若用 `file://` 打开，部分浏览器对 `fetch` 有限制，属静态站点通用限制。

## 后续可扩展（非本期范围）

- 冲突检测（mtime / 版本号）。
- 自动压缩大图、WebP 转换。
- 仅 `localhost` 以外的部署时增加认证或 CSRF 防护。
