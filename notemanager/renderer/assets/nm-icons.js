/* NoteManager: shared line-icon set for editor toolbars.
   Icons are inline SVG so they follow the current theme through `currentColor`. */
(function () {
  'use strict';

  var ICONS = {
    save: '<path d="M5 3h11l3 3v15H5z"/><path d="M8 3v6h7V3"/><path d="M8 16h8v5H8z"/>',
    new: '<path d="M12 5v14M5 12h14"/>',
    image: '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="8.5" cy="9" r="1.5"/><path d="M4 17l5-5 4 4 3-3 4 4"/>',
    'template-image': '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M4 17l5-5 4 4 3-3 4 4"/><path d="M8 8h8M8 11h5"/>',
    import: '<path d="M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"/><path d="M12 3v11M8 10l4 4 4-4"/>',
    export: '<path d="M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"/><path d="M12 14V3M8 7l4-4 4 4"/>',
    command: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 9l3 3-3 3M12 15h5"/>',
    format: '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 7h8M8 11h8M8 15h5"/>',
    settings: '<circle cx="12" cy="12" r="3"/><path d="M19 12a7 7 0 0 0-.1-1l2-1.5-2-3.4-2.3 1a7 7 0 0 0-1.7-1l-.3-2.6h-4l-.3 2.6a7 7 0 0 0-1.7 1l-2.3-1-2 3.4 2 1.5a7 7 0 0 0 0 2l-2 1.5 2 3.4 2.3-1a7 7 0 0 0 1.7 1l.3 2.6h4l.3-2.6a7 7 0 0 0 1.7-1l2.3 1 2-3.4-2-1.5a7 7 0 0 0 .1-1z"/>',
    delete: '<path d="M4 7h16M9 7V4h6v3M7 7l1 14h8l1-14M10 11v6M14 11v6"/>',
    reference: '<path d="M10 13a4 4 0 0 0 5.7 0l2.8-2.8a4 4 0 0 0-5.7-5.7L11 6.3"/><path d="M14 11a4 4 0 0 0-5.7 0L5.5 13.8a4 4 0 0 0 5.7 5.7l1.8-1.8"/>',
    rename: '<path d="M4 20h4l11-11-4-4L4 16v4zM13 7l4 4"/>',
    convert: '<path d="M20 11a8 8 0 0 0-14-5L4 8"/><path d="M4 4v4h4"/><path d="M4 13a8 8 0 0 0 14 5l2-2"/><path d="M20 20v-4h-4"/>',
    table: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M3 14h18M9 4v16M15 4v16"/>',
    math: '<path d="M6 4h12l-6 8 6 8H6"/><path d="M18 7v10"/>',
    mermaid: '<circle cx="6" cy="6" r="2"/><circle cx="18" cy="8" r="2"/><circle cx="11" cy="18" r="2"/><path d="M8 7l8 1M7 8l3 8M17 10l-5 6"/>',
    object: '<path d="M12 2.8l8 4.4v9.6l-8 4.4-8-4.4V7.2z"/><path d="M12 12l8-4.4M12 12l-8-4.4M12 12v9"/>',
    split: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M12 4v16"/>',
    sync: '<path d="M7 4v12M4 7l3-3 3 3M17 20V8M14 17l3 3 3-3"/>',
    external: '<path d="M14 4h6v6M20 4l-9 9"/><path d="M11 6H5a2 2 0 0 0-2 2v11a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2v-6"/>',
    assets: '<path d="M5 4l3 14M8 18h10M9 9l10-2 2 5-11 2M13 6l2 9"/>',
    close: '<path d="M6 6l12 12M18 6L6 18"/>',
    check: '<path d="M5 12l4 4L19 6"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    minus: '<path d="M5 12h14"/>',
    'row-add': '<path d="M4 6h10M4 12h10M17 9v8M13 13h8"/>',
    'row-del': '<path d="M4 6h10M4 12h10M13 13h8"/>',
    'col-add': '<path d="M6 4v10M12 4v10M15 17h8M19 13v8"/>',
    'col-del': '<path d="M6 4v10M12 4v10M15 17h8"/>',
    edit: '<path d="M4 20h4l11-11-4-4L4 16v4zM13 7l4 4"/>',
    clear: '<path d="M4 16l8-8 5 5-8 8H4zM9 11l5 5M14 6l4 4"/>',
    'zoom-fit': '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5M9 12h6M12 9v6"/>',
    'zoom-orig': '<rect x="5" y="5" width="14" height="14" rx="1"/><path d="M8 10h2M14 10h2M11 15h2"/>',
    copy: '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M4 16V6a2 2 0 0 1 2-2h10"/>',
    select: '<path d="M5 3l2 16 4-5 5 2z"/>',
    ellipse: '<circle cx="12" cy="12" r="8"/>',
    rect: '<rect x="4" y="5" width="16" height="14" rx="2"/>',
    arrow: '<path d="M4 20L20 4M13 4h7v7"/>',
    polyline: '<path d="M3 17l5-8 5 4 8-9"/><circle cx="3" cy="17" r="1"/><circle cx="8" cy="9" r="1"/><circle cx="13" cy="13" r="1"/><circle cx="21" cy="4" r="1"/>',
    bezier: '<path d="M4 18C8 5 16 5 20 18"/><circle cx="4" cy="18" r="1.5"/><circle cx="20" cy="18" r="1.5"/><path d="M4 18L8 5M20 18l-4-13"/>',
    callout: '<path d="M4 5h16v11H9l-5 4z"/>',
    text: '<path d="M5 4h14M12 4v16M8 20h8"/>',
    'shape-rect': '<rect x="5" y="7" width="14" height="10"/>',
    'shape-round': '<rect x="5" y="7" width="14" height="10" rx="3"/>',
    'shape-diamond': '<path d="M12 4l8 8-8 8-8-8z"/>',
    'shape-circle': '<circle cx="12" cy="12" r="7"/>',
    'shape-db': '<ellipse cx="12" cy="7" rx="6" ry="2.5"/><path d="M6 7v10c0 1.4 2.7 2.5 6 2.5s6-1.1 6-2.5V7M6 12c0 1.4 2.7 2.5 6 2.5s6-1.1 6-2.5"/>',
    'shape-subprocess': '<rect x="4" y="7" width="16" height="10"/><path d="M7 5v14M17 5v14"/>',
    'shape-arrow': '<path d="M4 12h15M14 7l5 5-5 5"/>',
    'shape-subgraph': '<rect x="4" y="5" width="16" height="14" rx="1" stroke-dasharray="3 2"/><rect x="8" y="9" width="8" height="6"/>',
    'shape-note': '<path d="M5 5h14v10l-4 4H5zM15 19v-4h4"/>',
    'shape-participant': '<circle cx="12" cy="7" r="3"/><path d="M6 20v-4a6 6 0 0 1 12 0v4"/>',
    'shape-message': '<path d="M4 6h16v10H9l-5 4zM9 11h6"/>',
    'shape-loop': '<path d="M5 12a7 7 0 0 1 12-4l2 2M19 12a7 7 0 0 1-12 4l-2-2"/><path d="M19 5v5h-5M5 19v-5h5"/>',
    'shape-condition': '<path d="M12 4l8 8-8 8-8-8z"/><path d="M9.5 12a2.5 2.5 0 1 1 4.3 1.7L12 15"/>',
    'shape-activate': '<rect x="5" y="5" width="14" height="14" rx="2"/><path d="M10 9l5 3-5 3z"/>',
    'shape-deactivate': '<rect x="5" y="5" width="14" height="14" rx="2"/><path d="M9 9h6v6H9z"/>',
    'shape-class': '<rect x="5" y="4" width="14" height="16"/><path d="M5 9h14M5 14h14"/>',
    'shape-interface': '<circle cx="12" cy="8" r="4"/><path d="M12 12v8"/>',
    'shape-change-arrow': '<path d="M3 16c4-6 8-7 12-3"/><path d="M12 8l5 5-6 4"/>',
    'shape-attr': '<path d="M5 7h14M5 12h14M5 17h9"/>',
    'shape-method': '<path d="M7 5v14M5 19h4M10 8a2 2 0 0 1 3-1l4 4a2 2 0 0 1 0 3l-3 3M17 5l2 2"/>',
    'shape-inherit': '<path d="M12 4l7 12H5z"/><path d="M12 9v7M9 13l3 3 3-3"/>',
    'shape-compose': '<path d="M12 4l5 4-5 4-5-4z"/><path d="M12 12v8"/>',
    'shape-aggregate': '<path d="M12 4l5 4-5 4-5-4z"/><path d="M12 12v8"/>',
    'shape-associate': '<path d="M4 12h16"/><circle cx="4" cy="12" r="1"/><circle cx="20" cy="12" r="1"/>',
    'shape-depend': '<path d="M4 12h14" stroke-dasharray="3 2"/><path d="M14 8l4 4-4 4"/>',
    'shape-start': '<circle cx="12" cy="12" r="8"/><path d="M10 8l6 4-6 4z"/>',
    'shape-end': '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/>',
    'shape-transition': '<path d="M4 12h15M14 7l5 5-5 5"/>',
    'shape-state': '<rect x="4" y="6" width="16" height="12" rx="3"/>',
    'shape-choice': '<path d="M12 4l8 8-8 8-8-8z"/>',
    'shape-fork': '<path d="M12 4v16M7 4v3M17 4v3"/>',
    'shape-join': '<path d="M12 4v16M7 17v3M17 17v3"/>',
    'shape-entity': '<rect x="4" y="5" width="16" height="14"/><path d="M4 10h16"/>',
    'shape-field': '<path d="M5 7h14M5 12h14M5 17h9"/>',
    'shape-one-many': '<path d="M6 9v6M12 12h6M15 9l3 3-3 3"/><circle cx="5" cy="12" r="1"/>',
    'shape-one-one': '<path d="M6 9v6M18 9v6M9 12h6"/>',
    'shape-many-many': '<path d="M5 9v6M19 9v6M8 12h8"/>',
    'shape-key': '<circle cx="8" cy="9" r="3"/><path d="M11 9h9M16 9v3M19 9v2"/>',
    'shape-partition': '<rect x="4" y="5" width="16" height="14"/><path d="M4 10h16M4 14h16"/>',
    'shape-task': '<path d="M4 8h16v8H4z"/><path d="M4 12h16"/>',
    'shape-milestone': '<path d="M12 4l8 8-8 8-8-8z"/>',
    'shape-status': '<circle cx="12" cy="12" r="8"/><path d="M8 12l3 3 5-6"/>',
    'shape-data': '<circle cx="12" cy="12" r="8"/><path d="M12 12V4M12 12l6 4"/>',
    'shape-commit': '<path d="M3 12h6M15 12h6"/><circle cx="12" cy="12" r="3"/>',
    'shape-branch': '<path d="M6 4v16M6 10c4 0 7-3 7-6M13 8c0 5-3 8-7 8"/><circle cx="6" cy="4" r="1.5"/><circle cx="13" cy="4" r="1.5"/><circle cx="6" cy="20" r="1.5"/>',
    'shape-merge': '<path d="M6 4v7c0 4 3 6 7 6M13 4v4c0 3 2 5 5 5"/><path d="M14 13l4 4-4 4"/>',
    'shape-tag': '<path d="M4 5h8l8 8-8 6-8-8z"/><circle cx="8" cy="9" r="1.2"/>'
  };

  function svg(name) {
    var inner = ICONS[name] || '<circle cx="12" cy="12" r="8"/>';
    return '<svg class="nm-icon-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
      'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" ' +
      'focusable="false">' + inner + '</svg>';
  }

  function html(name) { return svg(name); }

  function set(button, name, label, title) {
    if (!button) return;
    button.innerHTML = svg(name);
    if (title) button.title = title;
    if (label) button.setAttribute('aria-label', label);
  }

  function apply(root) {
    var scope = root || document;
    var nodes = scope.querySelectorAll ? scope.querySelectorAll('[data-nm-icon]') : [];
    Array.prototype.forEach.call(nodes, function (el) {
      el.innerHTML = svg(el.getAttribute('data-nm-icon'));
    });
  }

  window.NmIcons = { svg: svg, html: html, set: set, apply: apply };
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () { apply(document); });
  } else {
    apply(document);
  }
})();
