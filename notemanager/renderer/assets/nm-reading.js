/* Per-browser reading state: read/unread, stars, recent, last visit. */
(function () {
    'use strict';

    var _CATALOG = {
        'reading.read_done': { zh: '已读 ✓', en: 'Read ✓' },
        'reading.mark_read': { zh: '标记已读', en: 'Mark Read' },
        'reading.read_done_title': { zh: '点击标记为未读', en: 'Click to mark as unread' },
        'reading.mark_read_title': { zh: '标记这篇文档为已读', en: 'Mark this document as read' },
        'reading.starred': { zh: '★ 已星标', en: '★ Starred' },
        'reading.star': { zh: '☆ 星标', en: '☆ Star' },
        'reading.unstar_doc': { zh: '取消星标', en: 'Remove star' },
        'reading.unstar_dir': { zh: '取消星标目录', en: 'Remove directory star' },
        'reading.star_doc': { zh: '加入星标', en: 'Star document' },
        'reading.star_dir': { zh: '星标目录', en: 'Star directory' },
        'reading.project_home': { zh: '工程首页', en: 'Project Home' },
        'reading.my_reading': { zh: '我的阅读', en: 'My Reading' },
        'reading.stats': {
            zh: '已读 {read} / {total} · 星标 {starred}',
            en: 'Read {read} / {total} · Starred {starred}'
        },
        'reading.recent_updates': { zh: '最近更新', en: 'Recent Updates' },
        'reading.since_last': { zh: '自上次访问以来（{count}）', en: 'Since Last Visit ({count})' },
        'reading.no_docs': { zh: '还没有文档', en: 'No documents yet' },
        'reading.no_changes': { zh: '没有新的变化', en: 'No new changes' },
        'reading.unread': { zh: '待读（{count}）', en: 'Unread ({count})' },
        'reading.all_read': { zh: '全部已读', en: 'All caught up' },
        'reading.starred_card': { zh: '星标（{count}）', en: 'Starred ({count})' },
        'reading.no_starred': { zh: '还没有星标条目', en: 'No starred items yet' },
        'reading.recent_opened': { zh: '最近打开', en: 'Recently Opened' },
        'reading.no_opened': { zh: '还没有打开记录', en: 'No recently opened items' }
    };
    if (window.NmI18n && typeof window.NmI18n.register === 'function') {
        window.NmI18n.register(_CATALOG);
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
    var page = body.getAttribute('data-nm-page-path') || '';
    if (!project || !page) return;

    var STORAGE_KEY = 'nm-reading:' + project;
    var state = loadState();
    var autoReadTimer = null;
    var lastHomeData = null;
    var lastVisitBaseline = state.lastVisit;

    function now() { return Date.now() / 1000; }

    function loadState() {
        var s = {read: {}, star: {}, recent: [], lastVisit: 0};
        try {
            var raw = localStorage.getItem(STORAGE_KEY);
            var parsed = raw ? JSON.parse(raw) : null;
            if (parsed && typeof parsed === 'object') {
                s.read = parsed.read && typeof parsed.read === 'object' ? parsed.read : {};
                s.star = parsed.star && typeof parsed.star === 'object' ? parsed.star : {};
                s.recent = Array.isArray(parsed.recent) ? parsed.recent : [];
                s.lastVisit = Number(parsed.lastVisit) || 0;
            }
        } catch (e) {}
        return s;
    }

    function saveState() {
        try { localStorage.setItem(STORAGE_KEY, JSON.stringify(state)); } catch (e) {}
    }

    function markRecent(path) {
        state.recent = [path].concat(state.recent.filter(function (p) { return p !== path; })).slice(0, 10);
        saveState();
    }

    function isDocumentPage() {
        return !!page && page !== 'index.html';
    }

    function directoryFromHash() {
        var marker = '#nm-dir=';
        var h = String(location.hash || '');
        if (h.indexOf(marker) !== 0) return '';
        try { return decodeURIComponent(h.slice(marker.length)); }
        catch (e) { return h.slice(marker.length); }
    }

    function directoryKey(dir) {
        return 'dir:' + String(dir || '');
    }

    function controlTarget() {
        if (isDocumentPage()) return {key: page, document: true};
        if (page === 'index.html') {
            var dir = directoryFromHash();
            return {key: directoryKey(dir), document: false, dir: dir};
        }
        return null;
    }

    function renderControls() {
        var host = document.getElementById('nm-reading-controls');
        var target = controlTarget();
        if (!host || !target) return;
        if (target.document) markRecent(page);
        host.innerHTML = '';

        var readBtn = null;
        if (target.document) {
            readBtn = document.createElement('button');
            readBtn.type = 'button';
            readBtn.className = 'nm-reading-btn';
        }
        var starBtn = document.createElement('button');
        starBtn.type = 'button';
        starBtn.className = 'nm-reading-btn';

        function refresh() {
            if (readBtn) {
                var read = !!state.read[page];
                readBtn.textContent = _t(read ? 'reading.read_done' : 'reading.mark_read');
                readBtn.title = _t(read ? 'reading.read_done_title' : 'reading.mark_read_title');
                readBtn.classList.toggle('active', read);
            }
            var star = !!state.star[target.key];
            starBtn.textContent = _t(star ? 'reading.starred' : 'reading.star');
            starBtn.title = _t(star
                ? (target.document ? 'reading.unstar_doc' : 'reading.unstar_dir')
                : (target.document ? 'reading.star_doc' : 'reading.star_dir'));
            starBtn.classList.toggle('active', star);
        }

        if (readBtn) {
            readBtn.addEventListener('click', function () {
                if (autoReadTimer) {
                    clearTimeout(autoReadTimer);
                    autoReadTimer = null;
                }
                if (state.read[page]) delete state.read[page];
                else state.read[page] = now();
                saveState();
                refresh();
            });
        }
        starBtn.addEventListener('click', function () {
            if (state.star[target.key]) delete state.star[target.key];
            else state.star[target.key] = now();
            saveState();
            refresh();
        });
        if (readBtn) host.appendChild(readBtn);
        host.appendChild(starBtn);
        refresh();

        // Opening a document counts as reading it after a short dwell time;
        // the explicit button can still mark it unread again.
        if (target.document) {
            autoReadTimer = setTimeout(function () {
                if (!state.read[page]) {
                    state.read[page] = now();
                    saveState();
                    refresh();
                }
            }, 2000);
        }
    }

    function makeItem(doc, showDate) {
        var li = document.createElement('li');
        var a = document.createElement('a');
        a.href = doc.path;
        a.textContent = doc.title || doc.path;
        li.appendChild(a);
        if (showDate && doc.date) {
            var date = document.createElement('span');
            date.className = 'nm-reading-date';
            date.textContent = doc.date || '';
            li.appendChild(date);
        }
        return li;
    }

    function directoryTitle(dir) {
        if (dir) return String(dir).split('/').pop();
        var h = document.querySelector('#nm-panel-render h1');
        return (h && h.textContent.trim()) || _t('reading.project_home');
    }

    function renderHome(data, keepLastVisit) {
        lastHomeData = data;
        var home = document.getElementById('nm-reading-home');
        if (!home || !data) return;
        var docs = Array.isArray(data.docs) ? data.docs : [];
        var starredDirItems = Object.keys(state.star)
            .filter(function (key) { return key.indexOf('dir:') === 0; })
            .map(function (key) {
                var dir = key.slice(4);
                return {
                    path: dir ? 'index.html#nm-dir=' + encodeURIComponent(dir) : 'index.html',
                    title: directoryTitle(dir),
                    date: '',
                    _starKey: key
                };
            });
        if (!docs.length && !starredDirItems.length) return;
        var byPath = Object.create(null);
        docs.forEach(function (d) { byPath[d.path] = d; });

        var baseline = keepLastVisit ? lastVisitBaseline : state.lastVisit;
        var firstVisit = !baseline;
        var changed = firstVisit
            ? docs.slice(0, 6)
            : docs.filter(function (d) { return d.mtime > baseline + 1; }).slice(0, 6);
        var unread = docs.filter(function (d) { return !state.read[d.path]; });
        var starredDocs = docs.filter(function (d) { return state.star[d.path]; })
            .map(function (d) {
                var item = Object.assign({}, d);
                item._starKey = d.path;
                return item;
            });
        var starred = starredDocs.concat(starredDirItems);
        starred.sort(function (a, b) {
            return (state.star[b._starKey] || 0) - (state.star[a._starKey] || 0);
        });
        var recent = state.recent.map(function (p) { return byPath[p]; }).filter(Boolean);
        var readCount = docs.length - unread.length;

        home.innerHTML = '';
        var panel = document.createElement('section');
        panel.className = 'nm-reading-panel';

        var head = document.createElement('div');
        head.className = 'nm-reading-heading';
        var h2 = document.createElement('h2');
        h2.textContent = _t('reading.my_reading');
        head.appendChild(h2);
        var stats = document.createElement('span');
        stats.className = 'nm-reading-stats';
        stats.textContent = _t('reading.stats', {
            read: readCount,
            total: docs.length,
            starred: starred.length
        });
        head.appendChild(stats);
        panel.appendChild(head);

        var grid = document.createElement('div');
        grid.className = 'nm-reading-grid';

        function card(title, items, emptyText, showDate) {
            var box = document.createElement('div');
            box.className = 'nm-reading-card';
            var h = document.createElement('h3');
            h.textContent = title;
            box.appendChild(h);
            if (!items.length) {
                var p = document.createElement('p');
                p.className = 'nm-reading-empty';
                p.textContent = emptyText;
                box.appendChild(p);
            } else {
                var ul = document.createElement('ul');
                items.forEach(function (doc) { ul.appendChild(makeItem(doc, showDate)); });
                box.appendChild(ul);
            }
            return box;
        }

        grid.appendChild(card(
            firstVisit ? _t('reading.recent_updates') : _t('reading.since_last', {count: changed.length}),
            changed,
            _t(firstVisit ? 'reading.no_docs' : 'reading.no_changes'),
            true
        ));
        grid.appendChild(card(
            _t('reading.unread', {count: unread.length}),
            unread.slice(0, 4),
            _t('reading.all_read'),
            true
        ));
        grid.appendChild(card(
            _t('reading.starred_card', {count: starred.length}),
            starred.slice(0, 4),
            _t('reading.no_starred'),
            true
        ));
        grid.appendChild(card(
            _t('reading.recent_opened'),
            recent.slice(0, 4),
            _t('reading.no_opened'),
            false
        ));
        panel.appendChild(grid);
        home.appendChild(panel);

        // Update only after rendering: the next homepage visit is a new baseline.
        if (!keepLastVisit) {
            lastVisitBaseline = state.lastVisit;
            state.lastVisit = now();
            saveState();
        }
    }

    function loadHome() {
        var home = document.getElementById('nm-reading-home');
        if (!home) return;
        var src = home.getAttribute('data-nm-activity-src');
        if (!src) return;
        fetch(src, {cache: 'no-cache'}).then(function (r) {
            if (!r.ok) throw new Error('activity fetch failed');
            return r.json();
        }).then(renderHome).catch(function () {
            home.hidden = true;
        });
    }

    renderControls();
    loadHome();

    // Returning to a cached homepage should reflect the latest read/star state.
    window.addEventListener('pageshow', function (event) {
        if (event.persisted) {
            state = loadState();
            renderControls();
            loadHome();
        }
    });
    // The landing overview changes #nm-dir without a page reload; keep the
    // directory star button in sync with the directory being viewed.
    function refreshReadingControls() {
        state = loadState();
        renderControls();
    }
    window.addEventListener('hashchange', refreshReadingControls);
    window.addEventListener('popstate', refreshReadingControls);
    window.addEventListener('nm-dir-changed', refreshReadingControls);
    if (window.NmI18n && typeof window.NmI18n.onChange === 'function') {
        window.NmI18n.onChange(function () {
            renderControls();
            if (lastHomeData) renderHome(lastHomeData, true);
        });
    }
})();
