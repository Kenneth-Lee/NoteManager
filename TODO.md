需求：

* md/rst互转（convert）
  * 支持命令行nmr converto --to md/rst（完成）
  * 支持在webui命令行运行一样的命令（完成）
  * 支持webui导出（完成）
  * 支持自动把动态渲染图转成普通图片
  * 支持自动把图片标注转成普通图片

* rebuild现在每次重建，但有些改变（比如修改了.nmrignore，这种更新能否有轻量级
  的重建？）

Bug：

* .nmrignore中设置了“build”和“_*”，但如果这个目录不从工程根目录算起，就不会忽
  略。
