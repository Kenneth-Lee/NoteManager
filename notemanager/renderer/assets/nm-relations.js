/* Deterministic backlinks / related documents panel. */
(function () {
    'use strict';
    /* 临时页没有 _index/relations.json，反向链接请求只会得到 404。 */
    if ((window.NM_PROFILE || {}).flavor === 'temp') return;
    var el = null;
    var src = '';
    var path = '';
    var prefix = '';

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
        var label = title + '（' + count + '）';
        if (titleHref) {
            var titleLink = document.createElement('a');
            titleLink.href = titleHref;
            titleLink.textContent = label;
            titleLink.title = '回到项目主页并定位到当前目录（Alt+↑ 或 Ctrl/⌘+Alt+U）';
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
        if (!doc) return;
        var hasAny = (doc.same_dir || []).length ||
            (doc.backlinks || []).length || (doc.outgoing || []).length ||
            (doc.related || []).length;
        if (!hasAny && !doc.orphan) return;

        var panel = document.createElement('section');
        panel.className = 'nm-related-panel';
        var heading = document.createElement('div');
        heading.className = 'nm-related-heading';
        var h2 = document.createElement('h2');
        h2.textContent = '文档关系';
        heading.appendChild(h2);
        if (doc.orphan) {
            var badge = document.createElement('span');
            badge.className = 'nm-related-orphan';
            badge.textContent = '孤立文档';
            badge.title = '没有入链，也没有出链';
            heading.appendChild(badge);
        }
        panel.appendChild(heading);
        var grid = document.createElement('div');
        grid.className = 'nm-related-grid';
        grid.appendChild(renderList(
            '同目录', doc.same_dir || [], '这个目录没有其他笔记',
            doc.same_dir_count, directoryHref()
        ));
        grid.appendChild(renderList('被引用', doc.backlinks || [], '还没有其他文档链接到这里', doc.backlink_count));
        grid.appendChild(renderList('引用', doc.outgoing || [], '这篇文档没有内部链接', doc.outgoing_count));
        grid.appendChild(renderList('相关文档', doc.related || [], '没有找到明显相关的文档', doc.related_count));
        panel.appendChild(grid);
        el.appendChild(panel);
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
