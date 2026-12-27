对象编辑
========

.. _对象-命令:

对象命令
--------

编辑器的“编辑/插入对象”按钮和冒号命令行都按当前光标位置处理对象。``:object`` 不带参数
时，会先识别光标处的 Mermaid 图、表格、公式或图片并编辑它；没有识别到对象时弹出新建选择框。
``:object <类型>`` 则直接创建指定类型；对光标处的图片也可以直接指定编辑方式：

.. code-block:: text

   :object tab       表格（也可写 table）
   :object math      公式（也可写 formula）
   :object mermaid   Mermaid 图
   :object png       PNG 图片对象
   :object jpg       JPG 图片对象
   :object svg       SVG 图片对象
   :object drawio    draw.io 图片对象
   :object          按光标处对象编辑；否则弹出选择
   :object annotate 图片标注（光标需在图片上）
   :object external 外部编辑器（光标需在图片上）
   :object internal 内置示意图编辑器（仅 SVG）

``:object png`` / ``:object jpg`` / ``:object svg`` / ``:object drawio`` 会直接在当前笔记
目录的 ``_static/`` 创建空白模板图片并插入引用；``:object image`` 则弹出图片类型选择框。
``:editobject`` 与 ``:object`` 相同。新插入的图片对象保存源码后，把光标放在图片引用上
执行 ``:object`` 会弹出图片编辑方式：SVG 可选图片标注、内置示意图编辑或外部编辑；其他图片
可选图片标注或外部编辑（drawio 仅外部编辑）。也可以用 ``:object annotate`` / ``:object external`` /
``:object internal`` 直接选择，不再弹框；写成 ``:object svg annotate``、``:object png external``
时第一个参数是当前图片类型，必须与实际图片匹配。

.. _对象-表格:

表格
----

工具栏的「编辑/插入对象」会自动识别光标所在对象：

- 光标在表格上时打开表格编辑器；
- 光标在公式上时打开公式编辑器；
- 光标在 Mermaid 图上时打开 Mermaid 编辑器；
- 光标在图片引用上时打开图片的“编辑”对话框：SVG 可选图片标注、内置示意图编辑或外部编辑，其他图片可选图片标注或外部编辑；
- 都不是时弹出新建对象选择。

表格编辑器同时支持 Markdown 管道表格以及 reST 的网格表（grid table）和简单表（simple table）：

- 支持在行/列前后增删行列（至少保留一行一列，Markdown 表格保留表头行）、合并与拆分单元格、切换表头、
  设置 Markdown 列对齐、单元格内多行换行以及撤销/重做；
- reST 网格表支持并保留跨行跨列合并，包含复杂块级语法的单元格保持只读原文以避免破坏结构；保存前会检
  查源文件中的目标表格是否已被外部改动；
- reST 的 ``.. list-table::``、``.. csv-table::``、``.. table::`` 指令表格以及内嵌 HTML 表格暂不在可视化
  表格编辑器中编辑，触发时会提示并回退到源码编辑。

.. _对象-公式:

公式
----

支持 Markdown/reST 行内和行间公式，使用 KaTeX 实时预览。

.. _对象-Mermaid:

Mermaid
-------

支持 Markdown 围栏和 reST ``code-block:: mermaid``。编辑器提供流程图、时序图、类图
等模板，以及带参数的元素面板。

.. _对象-图片:

图片
----

粘贴剪贴板图片会保存到源文件目录的 ``_static/`` 并插入引用；也可以导入本地文件或
URL 资源。

工具栏的“插入模板图片”或 ``:object png|jpg|svg|drawio`` 会在当前笔记目录的 ``_static/``
创建一张空白模板图并插入引用，支持 ``.png``、``.jpg``、``.svg`` 和 ``.drawio``。保存源码后
图片会渲染出来，点击图片上的“编辑”即可用外部编辑器继续绘制；绘制完成存盘后页面自动
更新。

图片上悬浮着“缩放 / 标注 / 编辑”三个按钮：缩放在对话框里放大细看（滚轮缩放、拖拽平移）
并预览显示宽度、给出 Markdown/reST 写法；Mermaid 图也有这个“缩放”按钮（只查看）；
标注在图片上画圈注、箭头和文字（存为旁路文件 ``.ann.svg``，不改原图）；**编辑** 用外部
编辑器打开这个文件——按扩展名在配置 ``image_editors`` 里选择，例如::

    "image_editors": {
      ".drawio": "drawio",
      ".svg": "inkscape",
      ".png": ["gimp", "{file}"]
    }

没配置的格式用系统默认程序打开。保存后页面自动刷新（不需要重建）。

.. _对象-drawio:

drawio
------

Markdown ``![](_static/图.drawio)`` 与 reST ``.. image::`` 引用 ``.drawio`` 文件时，图
**直接在页面里渲染** ，用 draw.io 的只读渲染器（离线自托管），不需要导出 png/svg；改了
``.drawio`` 保存后页面自动更新。draw.io 桌面版保存的压缩格式、多页图（工具栏切页）都支持。
``.drawio.svg`` / ``.drawio.png`` 这类自带图的文件仍按普通图片显示。drawio 图是动态渲染的，
特殊处理：只有“编辑”按钮，缩放用图上方工具栏自带的 zoom，标注请在 draw.io 里画。
源文件里的 ``{width=300px}`` 会按比例缩放整张图。首次打开含 drawio 图的页面会加载约 4 MB
的渲染器。
