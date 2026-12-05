# drawio 图与资源外部编辑器

## 1. 目标

用户希望笔记里能放 drawio 画的图，并且图片（任何格式）能调用外部编辑器编辑。
两条决定：

- **不导出**：`.drawio` 引用直接在页面里渲染，和 mermaid 同一思路（源码进页面、浏览器端
  渲染、不依赖外部程序、不产生派生文件）。改了 `.drawio`，页面自动更新。
- **编辑走外部程序**：按扩展名分派，用户在配置里决定每个格式用什么；不在浏览器里内嵌
  drawio 编辑器（约 20 MB 资源，且与"我们不管你的工具链"的定位相悖）。

## 2. 渲染

- 构建器 `_convert_drawio_images`：`<img src="x.drawio">`（md `![]()` 与 rst `.. image::`
  都生成 img）换成 `<div class="nm-drawio" data-nm-src="x.drawio" data-nm-line=N>`。
  `.drawio.svg` / `.drawio.png` 自带图，仍是 `<img>`。
- `.drawio` 加入 `_ASSET_EXTENSIONS`，构建时拷到 `html/_static` 供 `/p/N/` 访问。
- 前端 `nm-drawio.js`：页面有 `.nm-drawio` 时才加载自托管的
  `drawio-viewer-static.min.js`（draw.io 的 GraphViewer，Apache-2.0，3.7 MB），
  `fetch` XML 后 `GraphViewer.createViewerForElement` 渲染；工具栏 zoom / pages；
  失败回灌 `nmDiag.addRuntime`（带源码行号）。派生产物刷新后由 `__nmEnhanceRenderPanel`
  重跑。
- 支持 draw.io 的两种存储形式：未压缩的 `mxGraphModel` 与 `mxfile` 里 deflate+base64
  压缩页；也能读 `.drawio.svg/.png` 内嵌的 XML（viewer 自带）。
- 基础形状离线可用；云厂商图标库（AWS/Azure 等 stencil）不随包分发，viewer 默认从
  viewer.diagrams.net 取（联网），或把 stencil XML 放到 `_static` 并设 `STENCIL_PATH`。

## 3. 编辑

- 图片悬浮按钮组（缩放 / 标注）加 **编辑**。drawio 是动态渲染的图，特殊处理：只有“编辑”
  ——缩放用 viewer 工具栏自带的 zoom，标注在 draw.io 里画（叠层对缩放后的 svg 对不上，
  试过又撤了）。源文件里的宽度 `![..](x.drawio){width=300px}` 由构建器转到容器 style，
  渲染后按目标宽度 `graph.zoomTo`（viewer 的 `fitContainer` 是"容器随图"，svg 还带 min-width，
  直接设宽度无效）。
  点击 `POST /api/open_asset {project, path}` → `Daemon.open_asset`：路径限制在工程目录内 →
  `editor_launcher.open_asset(config.image_editors, file)`。
- 配置 `image_editors`：`{".drawio": "drawio", ".svg": "inkscape", ".png": ["gimp", "{file}"]}`，
  先试完整后缀（`.drawio.svg`）再试普通后缀（`.svg`）；都没配置就退回系统默认程序
  （`xdg-open` / `open` / `start`）。配置编辑器的表单只做了 `editor`，这个键在原始 JSON 里改。
- 保存后自动刷新：watcher 原先只处理 `.md/.rst/.txt`，图片改了页面不会更新。现在
  `_is_asset_event` 识别资源文件变化 → `sync_project_asset` 同步到 html 目录 →
  `build_complete` 通知页面局部刷新（不重建笔记）。

## 4. 不在范围

- 浏览器内嵌 drawio 编辑器（embed 协议 + 自托管 app）。
- 导出 `.html.zip` 中的 drawio 渲染（导出产物不含 viewer）。
