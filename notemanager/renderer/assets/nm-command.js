/* Ctrl/Cmd+K command palette + saved search views. */
(function () {
    'use strict';

    var _CATALOG = {
        'cmd_palette.type.chapter': { zh: '章节', en: 'Section' },
        'cmd_palette.type.label': { zh: '标签', en: 'Label' },
        'cmd_palette.type.index': { zh: '索引', en: 'Index' },
        'cmd_palette.type.dtag': { zh: '标记', en: 'Tag' },
        'cmd_palette.type.grep': { zh: '全文', en: 'Text' },
        'cmd_palette.type.dgrep': { zh: '目录全文', en: 'Dir Text' },
        'cmd_palette.type.fname': { zh: '文件名', en: 'Filename' },
        'cmd_palette.type.fn': { zh: '文件/目录', en: 'File/Dir' },
        'cmd_palette.type.dir': { zh: '目录', en: 'Directory' },
        'cmd_palette.prompt_view_name': { zh: '视图名称', en: 'View name' },
        'cmd_palette.saved_views.heading': { zh: '快捷视图', en: 'Saved Views' },
        'cmd_palette.saved_views.hint': { zh: 'Ctrl/⌘ K 搜索后可保存', en: 'Press Ctrl/⌘ K to search and save' },
        'cmd_palette.saved_views.empty': { zh: '还没有保存的搜索视图。', en: 'No saved search views yet.' },
        'cmd_palette.saved_views.delete': { zh: '删除视图', en: 'Delete view' },
        'cmd_palette.item.view': { zh: '视图：{name}', en: 'View: {name}' },
        'cmd_palette.item.temp_list': { zh: '所有临时页面', en: 'All Temporary Pages' },
        'cmd_palette.item.home': { zh: '回到项目首页', en: 'Project Home' },
        'cmd_palette.item.console': { zh: '返回控制台', en: 'Back to Console' },
        'cmd_palette.item.copy': { zh: '复制当前页面链接', en: 'Copy Current Page URL' },
        'cmd_palette.item.help': { zh: '打开应用帮助', en: 'Open Built-in Help' },
        'cmd_palette.item.help_detail': {
            zh: 'Vim、编辑器、对象和阅读说明',
            en: 'Vim, editor, objects, and reading guide'
        },
        'cmd_palette.item.shortcuts': { zh: '快捷键帮助', en: 'Keyboard Shortcuts' },
        'cmd_palette.item.save_view': { zh: '保存查询为视图', en: 'Save Query as View' },
        'cmd_palette.item.save_view_detail': { zh: '“{query}”', en: '"{query}"' },
        'cmd_palette.empty': { zh: '没有匹配项', en: 'No matching items' },
        'cmd_palette.help.aria': { zh: '快捷键帮助', en: 'Keyboard Shortcuts' },
        'cmd_palette.help.heading': { zh: '键盘快捷键', en: 'Keyboard Shortcuts' },
        'cmd_palette.help.close': { zh: '关闭', en: 'Close' },
        'cmd_palette.help.or': { zh: ' 或 ', en: ' or ' },
        'cmd_palette.help.k_open': { zh: '打开/关闭命令面板', en: 'Open/close command palette' },
        'cmd_palette.help.k_move': { zh: '在命令面板中选择', en: 'Navigate in command palette' },
        'cmd_palette.help.k_enter': { zh: '打开选中的文档或执行命令', en: 'Open selected document or run command' },
        'cmd_palette.help.k_esc': { zh: '关闭命令面板或本帮助', en: 'Close command palette or this help' },
        'cmd_palette.help.k_tabs': { zh: '切换到渲染 / 源文件 / 诊断', en: 'Switch to Render / Source / Diagnostics' },
        'cmd_palette.help.k_sidebar': { zh: '切换侧边栏目录 / 搜索结果', en: 'Switch sidebar TOC / Search Results' },
        'cmd_palette.help.k_split': { zh: '切换分屏（文档页）', en: 'Toggle split view (note pages)' },
        'cmd_palette.help.k_external': { zh: '用外部编辑器打开当前源文件', en: 'Open current source file in external editor' },
        'cmd_palette.help.k_parent': { zh: '回到项目主页并定位当前目录', en: 'Return to project home at current directory' },
        'cmd_palette.help.vim_dt': { zh: '渲染页 Vim', en: 'Render Vim' },
        'cmd_palette.help.vim_dd': {
            zh: '在编辑器为 Vim 模式的时候，渲染页也可以使用 Vim 键绑定进行移动，而且上述热键大部分可以不使用修饰键。',
            en: 'When Vim mode is enabled, Vim navigation keys also work on the render page and most shortcuts above work without modifiers.'
        },
        'cmd_palette.help.note_html': {
            zh: '命令面板可以搜索文档、打开页面、保存搜索视图。搜索框右侧的 <b>?</b> 可以查看搜索语法。',
            en: 'Use the command palette to search documents, open pages, and save search views. Click <b>?</b> next to the search box for search syntax.'
        },
        'cmd_palette.dialog.aria': { zh: '命令面板', en: 'Command Palette' },
        'cmd_palette.dialog.placeholder': { zh: '搜索文档，或输入命令…', en: 'Search documents or type a command…' },
        'cmd_palette.dialog.hint': {
            zh: '↑↓ 选择 · Enter 打开 · Esc 关闭 · 搜索后可保存视图',
            en: '↑↓ select · Enter open · Esc close · Save search as view'
        }
    };
    if (window.NmI18n && typeof window.NmI18n.register === 'function') {
        window.NmI18n.register(_CATALOG);
    }
    function _isEn() {
        if (!window.NmI18n) return window.NM_LANG === 'en';
        var l = typeof window.NmI18n.getLang === 'function' ? window.NmI18n.getLang() : window.NmI18n.lang;
        return l === 'en';
    }
    function _t(key, params) {
        if (window.NmI18n && typeof window.NmI18n.t === 'function') return window.NmI18n.t(key, params);
        var e = _CATALOG[key];
        var s = (e && (e.zh || e.en)) || key;
        if (params) {
            Object.keys(params).forEach(function (k) {
                s = s.split('{' + k + '}').join(params[k] == null ? '' : String(params[k]));
            });
        }
        return s;
    }

    var body = document.body;
    if (!body) return;
    var project = body.getAttribute('data-nm-project') || '';
    var isTemp = (window.NM_PROFILE || {}).flavor === 'temp';
    if (!project && !isTemp) return;
    var prefix = window.NM_PREFIX || '';
    /* 保存的视图跨工程共享：以前按工程路径派生的 project_id 分开存（nm-views:<id>），
       工程换了路径（合并目录、改目录名）就再也看不到旧视图了。视图只是查询串，跟工程走
       没有意义，所以统一放在一个 key 里；旧的按工程存的那些在首次加载时迁移过来。 */
    var VIEW_KEY = 'nm-views';
    var LEGACY_VIEW_PREFIX = 'nm-views:';
    function typeLabel(type) {
        var key = 'cmd_palette.type.' + type;
        return _CATALOG[key] ? _t(key) : type;
    }

    var views = loadViews();
    var overlay = null;
    var helpOverlay = null;
    var input = null;
    var list = null;
    var selected = 0;
    var items = [];
    var searchTimer = null;
    var queryId = 0;
    var currentDocs = [];

    function cleanViews(data) {
        if (!Array.isArray(data)) return [];
        return data.filter(function (v) { return v && v.name && v.query; });
    }

    function loadViews() {
        var current = [];
        try {
            current = cleanViews(JSON.parse(localStorage.getItem(VIEW_KEY) || '[]'));
        } catch (e) {
            current = [];
        }
        /* 迁移：把旧版本按工程存的视图（nm-views:<project_id>）并到共享列表里。
           同名以共享列表里的为准；旧 key 保留不删，降级回旧版本时还能用。 */
        var merged = current.slice();
        var names = {};
        merged.forEach(function (v) { names[v.name] = true; });
        var legacyKeys = [];
        try {
            for (var i = 0; i < localStorage.length; i++) {
                var key = localStorage.key(i);
                if (key && key.indexOf(LEGACY_VIEW_PREFIX) === 0) legacyKeys.push(key);
            }
        } catch (e) {
            legacyKeys = [];
        }
        var migrated = false;
        legacyKeys.forEach(function (key) {
            var data = [];
            try { data = cleanViews(JSON.parse(localStorage.getItem(key) || '[]')); } catch (e) { data = []; }
            data.forEach(function (v) {
                if (names[v.name]) return;
                names[v.name] = true;
                merged.push(v);
                migrated = true;
            });
        });
        if (migrated) {
            try { localStorage.setItem(VIEW_KEY, JSON.stringify(merged)); } catch (e) {}
        }
        return merged;
    }

    function saveViews() {
        try { localStorage.setItem(VIEW_KEY, JSON.stringify(views)); } catch (e) {}
    }

    function esc(value) {
        return String(value == null ? '' : value)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    }

    function openSearch(query) {
        if (window.nmRunSearch && window.nmRunSearch(query)) {
            closePalette();
            return;
        }
        var url = window.location.pathname + '?q=' + encodeURIComponent(query);
        window.location.href = url;
    }

    function saveView(query) {
        query = String(query || '').trim();
        if (!query) return;
        var name = window.prompt(_t('cmd_palette.prompt_view_name'), query);
        if (name === null) return;
        name = String(name || '').trim() || query;
        var found = null;
        views.forEach(function (v) { if (v.name === name) found = v; });
        if (found) {
            found.query = query;
        } else {
            views.push({name: name, query: query});
        }
        saveViews();
        renderHomeViews();
        closePalette();
    }

    function deleteView(name) {
        views = views.filter(function (v) { return v.name !== name; });
        saveViews();
        renderHomeViews();
        if (overlay && !overlay.hidden) renderPalette(input.value, false);
    }

    function renderHomeViews() {
        var host = document.getElementById('nm-saved-views');
        if (!host) return;
        host.innerHTML = '';
        var head = document.createElement('div');
        head.className = 'nm-saved-views-heading';
        var h2 = document.createElement('h2');
        h2.textContent = _t('cmd_palette.saved_views.heading');
        head.appendChild(h2);
        var hint = document.createElement('span');
        hint.className = 'nm-saved-views-hint';
        hint.textContent = _t('cmd_palette.saved_views.hint');
        head.appendChild(hint);
        host.appendChild(head);
        if (!views.length) {
            var empty = document.createElement('p');
            empty.className = 'nm-saved-views-empty';
            empty.textContent = _t('cmd_palette.saved_views.empty');
            host.appendChild(empty);
            return;
        }
        var listEl = document.createElement('div');
        listEl.className = 'nm-saved-view-list';
        views.forEach(function (view) {
            var chip = document.createElement('span');
            chip.className = 'nm-saved-view';
            var a = document.createElement('a');
            a.href = '?q=' + encodeURIComponent(view.query) + '&nm_search=1';
            a.textContent = view.name;
            a.title = view.query;
            a.addEventListener('click', function (event) {
                if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0) return;
                if (typeof window.nmRunSearch === 'function') {
                    event.preventDefault();
                    window.nmRunSearch(view.query);
                }
            });
            chip.appendChild(a);
            var btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'nm-saved-view-del';
            btn.textContent = '×';
            btn.title = _t('cmd_palette.saved_views.delete');
            btn.addEventListener('click', function (event) {
                event.preventDefault();
                event.stopPropagation();
                deleteView(view.name);
            });
            chip.appendChild(btn);
            listEl.appendChild(chip);
        });
        host.appendChild(listEl);
    }

    function makeItems(query, docs) {
        var q = String(query || '').trim();
        var out = [];
        if (!q) {
            views.forEach(function (view) {
                out.push({
                    kind: 'view', title: _t('cmd_palette.item.view', {name: view.name}),
                    detail: view.query, view: view
                });
            });
            if (isTemp) {
                out.push({kind: 'action', title: _t('cmd_palette.item.temp_list'), detail: '/temp/', action: 'temp-list'});
            } else {
                out.push({kind: 'action', title: _t('cmd_palette.item.home'), detail: 'Home', action: 'home'});
            }
            out.push({kind: 'action', title: _t('cmd_palette.item.console'), detail: '/', action: 'console'});
            out.push({kind: 'action', title: _t('cmd_palette.item.copy'), detail: location.href, action: 'copy'});
            out.push({kind: 'action', title: _t('cmd_palette.item.help'), detail: _t('cmd_palette.item.help_detail'), action: 'builtin-help'});
            out.push({kind: 'help', title: _t('cmd_palette.item.shortcuts'), detail: 'Ctrl/⌘ K · ↑/↓ · Enter · Esc'});
            return out;
        }
        (docs || []).forEach(function (doc) {
            var target = doc.path || '';
            if ((doc.type === 'grep' || doc.type === 'dgrep') && doc.line_start) {
                target += (target.indexOf('?') >= 0 ? '&' : '?') + 'highlight=' +
                    encodeURIComponent(String(doc.line_start));
            }
            out.push({
                kind: 'doc', title: doc.title || doc.path,
                detail: typeLabel(doc.type) + ' · ' + (doc.path || ''),
                path: target
            });
        });
        views.forEach(function (view) {
            if (view.name.toLowerCase().indexOf(q.toLowerCase()) >= 0 ||
                    view.query.toLowerCase().indexOf(q.toLowerCase()) >= 0) {
                out.push({
                    kind: 'view', title: _t('cmd_palette.item.view', {name: view.name}),
                    detail: view.query, view: view
                });
            }
        });
        if (!isTemp) {
            out.push({
                kind: 'save', title: _t('cmd_palette.item.save_view'),
                detail: _t('cmd_palette.item.save_view_detail', {query: q}), query: q
            });
        }
        return out;
    }

    function renderPalette(query, resetSelection, docs) {
        if (!list) return;
        if (docs !== undefined) currentDocs = docs || [];
        else if (!String(query || '').trim()) currentDocs = [];
        items = makeItems(query, currentDocs);
        if (resetSelection) selected = 0;
        if (selected >= items.length) selected = Math.max(0, items.length - 1);
        list.innerHTML = '';
        if (!items.length) {
            var empty = document.createElement('div');
            empty.className = 'nm-cmd-empty';
            empty.textContent = _t('cmd_palette.empty');
            list.appendChild(empty);
            return;
        }
        items.forEach(function (item, index) {
            var row = document.createElement('div');
            row.className = 'nm-cmd-item' + (index === selected ? ' selected' : '');
            row.dataset.index = String(index);
            var title = document.createElement('div');
            title.className = 'nm-cmd-title';
            title.textContent = item.title;
            row.appendChild(title);
            var detail = document.createElement('div');
            detail.className = 'nm-cmd-detail';
            detail.textContent = item.detail || '';
            row.appendChild(detail);
            row.addEventListener('mousedown', function (event) {
                event.preventDefault();
                selected = index;
                executeSelected();
            });
            list.appendChild(row);
        });
        var sel = list.querySelector('.nm-cmd-item.selected');
        if (sel) sel.scrollIntoView({block: 'nearest'});
    }

    function executeSelected() {
        var item = items[selected];
        if (!item) return;
        if (item.kind === 'doc') {
            window.location.href = prefix + item.path;
        } else if (item.kind === 'view') {
            openSearch(item.view.query);
        } else if (item.kind === 'save') {
            saveView(item.query);
        } else if (item.kind === 'help') {
            openShortcutsHelp();
        } else if (item.kind === 'action') {
            if (item.action === 'home') window.location.href = prefix + 'index.html';
            else if (item.action === 'temp-list') window.location.href = '/temp/';
            else if (item.action === 'console') window.location.href = '/';
            else if (item.action === 'copy') {
                if (navigator.clipboard) navigator.clipboard.writeText(location.href);
                closePalette();
            } else if (item.action === 'builtin-help') {
                try { sessionStorage.setItem('nm-help-from', location.href); } catch (e) {}
                window.location.href = '/help/index.html';
            }
        }
    }

    function ensureHelp() {
        if (helpOverlay) return;
        helpOverlay = document.createElement('div');
        helpOverlay.className = 'nm-help-overlay';
        helpOverlay.hidden = true;
        helpOverlay.innerHTML = '<div class="nm-help-dialog" role="dialog" aria-label="' + _t('cmd_palette.help.aria') + '">' +
            '<div class="nm-help-head"><h2>' + _t('cmd_palette.help.heading') + '</h2>' +
            '<button type="button" class="nm-help-close" aria-label="' + _t('cmd_palette.help.close') + '">×</button></div>' +
            '<dl class="nm-help-list">' +
            '<div><dt><kbd>Ctrl/⌘ K</kbd></dt><dd>' + _t('cmd_palette.help.k_open') + '</dd></div>' +
            '<div><dt><kbd>↑</kbd> <kbd>↓</kbd></dt><dd>' + _t('cmd_palette.help.k_move') + '</dd></div>' +
            '<div><dt><kbd>Enter</kbd></dt><dd>' + _t('cmd_palette.help.k_enter') + '</dd></div>' +
            '<div><dt><kbd>Esc</kbd></dt><dd>' + _t('cmd_palette.help.k_esc') + '</dd></div>' +
            '<div><dt><kbd>Ctrl/⌘+Alt+1/2/3</kbd>' + _t('cmd_palette.help.or') + '<kbd>Ctrl/⌘+Alt+C</kbd></dt><dd>' + _t('cmd_palette.help.k_tabs') + '</dd></div>' +
            '<div><dt><kbd>Ctrl/⌘+Alt+D</kbd> / <kbd>Ctrl/⌘+Alt+F</kbd></dt><dd>' + _t('cmd_palette.help.k_sidebar') + '</dd></div>' +
            '<div><dt><kbd>Ctrl/⌘+Alt+S</kbd></dt><dd>' + _t('cmd_palette.help.k_split') + '</dd></div>' +
            '<div><dt><kbd>Ctrl/⌘+Alt+E</kbd></dt><dd>' + _t('cmd_palette.help.k_external') + '</dd></div>' +
            '<div><dt><kbd>Alt+↑ / Ctrl/⌘+Alt+U</kbd></dt><dd>' + _t('cmd_palette.help.k_parent') + '</dd></div>' +
            '<div><dt><kbd>' + _t('cmd_palette.help.vim_dt') + '</kbd></dt><dd>' + _t('cmd_palette.help.vim_dd') + '</dd></div>' +
            '</dl>' +
            '<p class="nm-help-note">' + _t('cmd_palette.help.note_html') + '</p>' +
            '</div>';
        document.body.appendChild(helpOverlay);
        helpOverlay.addEventListener('mousedown', function (event) {
            if (event.target === helpOverlay) closeHelp();
        });
        var closeBtn = helpOverlay.querySelector('.nm-help-close');
        closeBtn.addEventListener('click', closeHelp);
    }

    function openHelp() {
        var url = '/help/index.html?from=' + encodeURIComponent(location.href);
        /* 命名窗口：与 nmHelp.open 一致，重复打开复用同一个帮助窗口。 */
        window.open(url, 'nm-help');
    }

    /* 快捷键说明是一个主题查询：直达内置帮助的快捷键页，而不是帮助首页。 */
    function openShortcutsHelp() {
        if (window.nmHelp && typeof window.nmHelp.open === 'function') {
            window.nmHelp.open(_isEn() ? 'hotkey_cmd' : '热键和命令');
        } else {
            openHelp();
        }
    }

    function closeHelp() {
        if (!helpOverlay) return;
        helpOverlay.hidden = true;
        if (!overlay || overlay.hidden) document.body.classList.remove('nm-cmd-open');
    }

    function ensurePalette() {
        if (overlay) return;
        overlay = document.createElement('div');
        overlay.className = 'nm-cmd-overlay';
        overlay.hidden = true;
        overlay.innerHTML = '<div class="nm-cmd-dialog" role="dialog" aria-label="' + _t('cmd_palette.dialog.aria') + '" data-i18n-aria-label="cmd_palette.dialog.aria">' +
            '<input id="nm-cmd-input" type="text" autocomplete="off" spellcheck="false" ' +
            'data-i18n-placeholder="cmd_palette.dialog.placeholder" placeholder="' + _t('cmd_palette.dialog.placeholder') + '">' +
            '<div id="nm-cmd-list" class="nm-cmd-list"></div>' +
            '<div class="nm-cmd-hint" data-i18n="cmd_palette.dialog.hint">' + _t('cmd_palette.dialog.hint') + '</div>' +
            '</div>';
        document.body.appendChild(overlay);
        input = document.getElementById('nm-cmd-input');
        list = document.getElementById('nm-cmd-list');
        overlay.addEventListener('mousedown', function (event) {
            if (event.target === overlay) closePalette();
        });
        input.addEventListener('input', function () {
            var q = input.value;
            clearTimeout(searchTimer);
            var id = ++queryId;
            renderPalette(q, true, []);
            if (!q.trim() || isTemp) return;
            searchTimer = setTimeout(function () {
                if (typeof window.nmSearchDocs !== 'function') return;
                window.nmSearchDocs(q, 8).then(function (docs) {
                    if (id === queryId) renderPalette(input.value, true, docs || []);
                }).catch(function () {
                    if (id === queryId) renderPalette(input.value, true, []);
                });
            }, 80);
        });
        input.addEventListener('keydown', function (event) {
            if (event.key === 'ArrowDown') {
                event.preventDefault();
                if (items.length) {
                    selected = (selected + 1) % items.length;
                    renderPalette(input.value, false);
                }
            } else if (event.key === 'ArrowUp') {
                event.preventDefault();
                if (items.length) {
                    selected = (selected - 1 + items.length) % items.length;
                    renderPalette(input.value, false);
                }
            } else if (event.key === 'Enter') {
                if (event.isComposing) return;
                event.preventDefault();
                executeSelected();
            } else if (event.key === 'Escape') {
                event.preventDefault();
                closePalette();
            }
        });
    }

    function openPalette() {
        ensurePalette();
        closeHelp();
        overlay.hidden = false;
        document.body.classList.add('nm-cmd-open');
        input.value = '';
        selected = 0;
        renderPalette('', true);
        setTimeout(function () { input.focus(); }, 0);
    }

    function closePalette() {
        if (!overlay) return;
        overlay.hidden = true;
        if (!helpOverlay || helpOverlay.hidden) document.body.classList.remove('nm-cmd-open');
    }

    function onPaletteKey(event) {
        if ((event.ctrlKey || event.metaKey) && !event.altKey &&
                String(event.key).toLowerCase() === 'k') {
            event.preventDefault();
            if (overlay && !overlay.hidden) closePalette();
            else openPalette();
        }
    }
    if (window.NmKeys) window.NmKeys.register('global', onPaletteKey);
    else document.addEventListener('keydown', onPaletteKey);

    document.addEventListener('keydown', function (event) {
        if (event.key === 'Escape' && helpOverlay && !helpOverlay.hidden) {
            event.preventDefault();
            closeHelp();
        }
    });

    var commandHint = document.getElementById('nm-command-hint-btn');
    if (commandHint) {
        commandHint.addEventListener('click', openPalette);
    }

    window.nmOpenCommandPalette = openPalette;
    window.nmOpenShortcutsHelp = openShortcutsHelp;
    /* 侧边栏搜索结果的“保存视图”按钮走这里：把当前查询存成视图（名字可以改） */
    window.nmSaveView = function (query) { saveView(query); };

    renderHomeViews();
    if (window.NmI18n && typeof window.NmI18n.onChange === 'function') {
        window.NmI18n.onChange(function () {
            renderHomeViews();
            if (helpOverlay && helpOverlay.hidden) {
                if (helpOverlay.parentNode) helpOverlay.parentNode.removeChild(helpOverlay);
                helpOverlay = null;
            }
            if (overlay && !overlay.hidden && input) {
                renderPalette(input.value, false);
            }
        });
    }
})();
