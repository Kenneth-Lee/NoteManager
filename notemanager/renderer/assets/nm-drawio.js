/* drawio 图的浏览器端渲染（docs/drawio.md）。
   构建器把引用 .drawio 的 <img> 换成 <div class="nm-drawio" data-nm-src=…>；这里按需加载
   draw.io 的只读渲染器（GraphViewer，自托管的 drawio-viewer-static.min.js，Apache-2.0），
   把 XML 直接画出来——与 mermaid 同一思路：不导出、不依赖外部程序。
   渲染错误回灌诊断（nmDiag.addRuntime），带源码行号。 */
(function () {
  'use strict';
  function renderAll(root) {
  root = root || document;
  var nodes = root.querySelectorAll('.nm-drawio[data-nm-src]:not([data-nm-done])');
  if (!nodes.length) return;
  var prefix = (function () {
    var s = document.querySelector('script[src*="nm-drawio.js"]');
    if (!s) return '/p/0/';
    return s.getAttribute('src').replace(/nm-drawio\.js.*$/, '');
  })();
  var loading = null;
  function loadViewer() {
    if (window.GraphViewer) return Promise.resolve();
    if (loading) return loading;
    loading = new Promise(function (resolve, reject) {
      var el = document.createElement('script');
      el.src = prefix + 'drawio-viewer-static.min.js';
      el.onload = function () { resolve(); };
      el.onerror = function () { reject(new Error('无法加载 drawio 渲染器 ' + el.src)); };
      document.head.appendChild(el);
    }).catch(function (e) { loading = null; throw e; });
    return loading;
  }
  function fail(node, msg) {
    node.classList.add('nm-drawio-error');
    var ph = node.querySelector('.nm-drawio-placeholder');
    if (ph) ph.textContent = 'drawio 图渲染失败：' + msg;
    if (window.nmDiag && window.nmDiag.addRuntime) {
      var ln = parseInt(node.getAttribute('data-nm-line'), 10) || 1;
      var src = node.getAttribute('data-nm-src') || '';
      try {
        window.nmDiag.addRuntime({key: 'drawio:' + ln + ':' + src, level: 'error', line: ln,
          message: 'drawio 渲染错误（' + src + '）：' + msg});
      } catch (e) {}
    }
  }
  /* 源文件里的宽度（![..](x.drawio){width=300px} → 容器 style.width）。viewer 给 svg 设了
     min-width=图原始宽度，而且它的 fitContainer 是“容器随图”，不是“图随容器”；所以按
     目标宽度/图原始宽度算缩放，用 graph.zoomTo 真的把图缩小。 */
  function applyWidth(node, viewer) {
    var w = parseInt(node.style.width, 10);
    var h = parseInt(node.style.height, 10);
    if ((!w && !h) || !viewer || !viewer.graph) return;
    try {
      var g = viewer.graph;
      var b = g.getGraphBounds();
      var scale = 1;
      if (w && b.width > 0) scale = w / b.width;
      else if (h && b.height > 0) scale = h / b.height;
      g.zoomTo(scale);
      var svg = node.querySelector('svg');
      if (svg) {
        svg.style.minWidth = '';
        svg.style.minHeight = '';
        if (w) svg.style.width = w + 'px';
        if (h) svg.style.height = h + 'px';
      }
      if (w) node.style.width = w + 'px';
    } catch (e) {}
  }
  function render(node, xml) {
    var cfg = {
      xml: xml,
      toolbar: 'zoom pages',
      'toolbar-position': 'top',
      resize: false,     // 尺寸由源文件的 width 决定（applyWidth），不让 viewer 自己 fit/resize
      'auto-fit': false,
      border: 8,
      lightbox: false,
      'dark-mode': 'auto',
      nav: true
    };
    node.setAttribute('data-mxgraph', JSON.stringify(cfg));
    node.classList.add('mxgraph');
    try {
      if (window.GraphViewer && typeof window.GraphViewer.createViewerForElement === 'function') {
        window.GraphViewer.createViewerForElement(node, function (viewer) {
          var ph = node.querySelector('.nm-drawio-placeholder');
          if (ph) ph.remove();
          node._nmViewer = viewer;
          applyWidth(node, viewer);
        });
        setTimeout(function () { if (!node.querySelector('svg')) fail(node, '渲染器没有产出图形（XML 可能不是 drawio 格式）'); }, 3000);
      } else {
        fail(node, 'GraphViewer 不可用');
      }
    } catch (e) {
      fail(node, String(e && e.message || e));
    }
  }
  function fetchXml(node) {
    var src = node.getAttribute('data-nm-src');
    var u = src;
    try { u = new URL(src, window.location.href).href; } catch (e) {}
    return fetch(u, {cache: 'no-store'}).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.text();
    });
  }
  Array.prototype.forEach.call(nodes, function (node) {
    node.setAttribute('data-nm-done', '1');
    loadViewer().then(function () {
      return fetchXml(node).then(function (xml) { render(node, xml); });
    }).catch(function (e) { fail(node, String(e && e.message || e)); });
  });
  }
  window.nmRenderDrawioNodes = renderAll;
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', function () { renderAll(document); });
  else renderAll(document);
})();
