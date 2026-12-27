/* Deterministic backlinks / related documents panel. */
(function () {
    'use strict';
    var _CATALOG = {
        'relations.count_fmt': { zh: '{title}（{count}）', en: '{title} ({count})' },
        'relations.dir_title': {
            zh: '回到项目主页并定位到当前目录（Alt+↑ 或 Ctrl/⌘+Alt+U）',
            en: 'Return to project home at current directory (Alt+↑ or Ctrl/⌘+Alt+U)'
        },
        'relations.heading': { zh: '文档关系', en: 'Document Relations' },
        'relations.orphan': { zh: '孤立文档', en: 'Orphan document' },
        'relations.orphan_title': { zh: '没有入链，也没有出链', en: 'No incoming or outgoing links' },
        'relations.same_dir': { zh: '同目录', en: 'Same Directory' },
        'relations.same_dir_empty': { zh: '这个目录没有其他笔记', en: 'No other notes in this directory' },
        'relations.backlinks': { zh: '被引用', en: 'Backlinks' },
        'relations.backlinks_empty': { zh: '还没有其他文档链接到这里', en: 'No other documents link here yet' },
        'relations.outgoing': { zh: '引用', en: 'Outgoing Links' },
        'relations.outgoing_empty': { zh: '这篇文档没有内部链接', en: 'No internal links in this document' },
        'relations.related': { zh: '相关文档', en: 'Related Documents' },
        'relations.related_empty': { zh: '没有找到明显相关的文档', en: 'No closely related documents found' }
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

    /* 临时页没有 _index/relations.json，反向链接请求只会得到 404。 */
    if ((window.NM_PROFILE || {}).flavor === 'temp') return;
    var el = null;
    var src = '';
    var path = '';
    var prefix = '';
    var lastDoc = null;

    /* 渲染面板局部刷新会把 #nm-related 整个换掉，所以每次加载都重新取节点和属性。 */
    function refreshRefs() {
        el = document.getElementById('nm-related');
        if (!el) return false;
        src = el.getAttribute('data-nm-related-src') || '';
        path = el.getAttribute('data-nm-related-path') || '';
        prefix = el.getAttribute('data-nm-related-prefix') || '';
        return !!(src && path);
    }

    function directoryHref() {
        var slash = path.lastIndexOf('/');
        var dir = slash >= 0 ? path.slice(0, slash) : '';
        return prefix + 'index.html' +
            (dir ? '#nm-dir=' + encodeURIComponent(dir) : '');
    }

    function goDirectory() {
        window.location.href = directoryHref();
    }

    function onDirectoryKey(event) {
        var altUp = event.altKey && !event.ctrlKey && !event.metaKey &&
            !event.shiftKey && event.key === 'ArrowUp';
        var ctrlAltU = (event.ctrlKey || event.metaKey) && event.altKey &&
            !event.shiftKey && String(event.code || '') === 'KeyU';
        if (!altUp && !ctrlAltU) return;
        var target = event.target;
        if (target && (target.isContentEditable ||
                /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName || ''))) return;
        event.preventDefault();
        goDirectory();
    }
    if (window.NmKeys) window.NmKeys.register('global', onDirectoryKey);
    else document.addEventListener('keydown', onDirectoryKey);

    function makeLink(item) {
        var a = document.createElement('a');
        a.href = prefix + item.path;
        a.textContent = item.title || item.path;
        return a;
    }

    function renderList(title, items, emptyText, total, titleHref) {
        var box = document.createElement('div');
        box.className = 'nm-related-col';
        var h = document.createElement('h3');
        var count = typeof total === 'number' ? total : items.length;
        var label = _t('relations.count_fmt', {title: title, count: count});
        if (titleHref) {
            var titleLink = document.createElement('a');
            titleLink.href = titleHref;
            titleLink.textContent = label;
            titleLink.title = _t('relations.dir_title');
            h.appendChild(titleLink);
        } else {
            h.textContent = label;
        }
        box.appendChild(h);
        if (!items.length) {
            var p = document.createElement('p');
            p.className = 'nm-related-empty';
            p.textContent = emptyText;
            box.appendChild(p);
            return box;
        }
        var ul = document.createElement('ul');
        items.forEach(function (item) {
            var li = document.createElement('li');
            li.appendChild(makeLink(item));
            if (item.snippet) {
                var snip = document.createElement('div');
                snip.className = 'nm-related-snippet';
                snip.textContent = item.snippet;
                li.appendChild(snip);
            }
            ul.appendChild(li);
        });
        box.appendChild(ul);
        return box;
    }

    function renderDoc(doc) {
        lastDoc = doc || null;
        if (!doc || !el) return;
        el.innerHTML = '';
        var hasAny = (doc.same_dir || []).length ||
            (doc.backlinks || []).length || (doc.outgoing || []).length ||
            (doc.related || []).length;
        if (!hasAny && !doc.orphan) return;

        var panel = document.createElement('section');
        panel.className = 'nm-related-panel';
        var heading = document.createElement('div');
        heading.className = 'nm-related-heading';
        var h2 = document.createElement('h2');
        h2.textContent = _t('relations.heading');
        heading.appendChild(h2);
        if (doc.orphan) {
            var badge = document.createElement('span');
            badge.className = 'nm-related-orphan';
            badge.textContent = _t('relations.orphan');
            badge.title = _t('relations.orphan_title');
            heading.appendChild(badge);
        }
        panel.appendChild(heading);
        var grid = document.createElement('div');
        grid.className = 'nm-related-grid';
        grid.appendChild(renderList(
            _t('relations.same_dir'), doc.same_dir || [], _t('relations.same_dir_empty'),
            doc.same_dir_count, directoryHref()
        ));
        grid.appendChild(renderList(_t('relations.backlinks'), doc.backlinks || [], _t('relations.backlinks_empty'), doc.backlink_count));
        grid.appendChild(renderList(_t('relations.outgoing'), doc.outgoing || [], _t('relations.outgoing_empty'), doc.outgoing_count));
        grid.appendChild(renderList(_t('relations.related'), doc.related || [], _t('relations.related_empty'), doc.related_count));
        panel.appendChild(grid);
        el.appendChild(panel);
    }

    if (window.NmI18n && typeof window.NmI18n.onChange === 'function') {
        window.NmI18n.onChange(function () {
            if (lastDoc && refreshRefs()) renderDoc(lastDoc);
        });
    }

    var loadSeq = 0;

    function loadStatic(seq) {
        var url = src + (src.indexOf('?') >= 0 ? '&' : '?') + '_nm=' + Date.now();
        fetch(url, {cache: 'no-store'}).then(function (r) {
            if (!r.ok) throw new Error('relations fetch failed');
            return r.json();
        }).then(function (data) {
            if (seq !== loadSeq) return;
            renderDoc(data && data.docs && data.docs[path]);
        }).catch(function () {
            // Relations are optional; never break the document page.
            if (seq === loadSeq) el.hidden = true;
        });
    }

    function apiDoc() {
        var profile = window.NM_PROFILE || {};
        if (profile.project_num === null || profile.project_num === undefined) {
            return Promise.reject(new Error('no project'));
        }
        var url = '/api/index/relations?project=' + encodeURIComponent(profile.project_num)
            + '&path=' + encodeURIComponent(path);
        return fetch(url, {cache: 'no-store'}).then(function (r) {
            if (!r.ok) throw new Error('relations api HTTP ' + r.status);
            return r.json();
        }).then(function (data) {
            if (!data || !data.ok || !Object.prototype.hasOwnProperty.call(data, 'doc')) {
                throw new Error('relations api unavailable');
            }
            return data.doc;
        });
    }

    function load() {
        if (!refreshRefs()) return;
        var seq = ++loadSeq;
        el.innerHTML = '';
        el.hidden = false;
        apiDoc().then(function (doc) {
            if (seq !== loadSeq) return;
            renderDoc(doc);
        }).catch(function () {
            if (seq !== loadSeq) return;
            loadStatic(seq);
        });
    }
    window.nmReloadRelations = load;
    load();
})();
