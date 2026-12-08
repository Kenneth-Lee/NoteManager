"""Shared browser bootstrap JS for NoteManager pages.

Each browser tab keeps a stable client id in ``window.name``.  The id survives
same-tab navigation/reload but is not shared with tabs opened from the page,
which is what the daemon uses to distinguish the main page from secondary
pages.
"""

CLIENT_BOOTSTRAP_JS = r"""
(function () {
    var ID_RE = /^[A-Za-z0-9_-]{1,40}$/;
    var id = '';
    try {
        var params = new URLSearchParams(window.location.search);
        var boot = params.get('nm_client_id');
        if (boot && ID_RE.test(boot)) {
            id = boot;
            params.delete('nm_client_id');
            var qs = params.toString();
            window.history.replaceState(
                null, '',
                window.location.pathname + (qs ? '?' + qs : '') + window.location.hash
            );
        }
    } catch (e) {}
    if (!id) {
        try {
            var name = String(window.name || '');
            if (ID_RE.test(name)) id = name;
        } catch (e) {}
    }
    if (!id) {
        var rnd = '';
        try {
            if (window.crypto && window.crypto.randomUUID) {
                rnd = window.crypto.randomUUID().replace(/-/g, '').slice(0, 12);
            }
        } catch (e) {}
        if (!rnd) rnd = Math.random().toString(16).slice(2) + Date.now().toString(16);
        id = 'nm-' + rnd;
    }
    try { window.name = id; } catch (e) {}
    window.NM_CLIENT_ID = id;

    function updatePageIdBadge(value) {
        var badge = document.getElementById('nm-page-id');
        if (!badge) return;
        badge.setAttribute('data-page-id', value);
        badge.textContent = '页面: ' + value;
        badge.title = '页面 ID: ' + value + '（点击复制，可用于 nmr view/search --id）';
    }
    updatePageIdBadge(id);

    var pageIdBadge = document.getElementById('nm-page-id');
    if (pageIdBadge) {
        var copyPageId = function () {
            var value = pageIdBadge.getAttribute('data-page-id') || window.NM_CLIENT_ID || '';
            if (!value) return;
            var done = function () {
                pageIdBadge.textContent = '已复制: ' + value;
                pageIdBadge.classList.add('copied');
                setTimeout(function () {
                    pageIdBadge.textContent = '页面: ' + value;
                    pageIdBadge.classList.remove('copied');
                }, 900);
            };
            if (navigator.clipboard && navigator.clipboard.writeText) {
                navigator.clipboard.writeText(value).then(done).catch(function () {});
            } else {
                var ta = document.createElement('textarea');
                ta.value = value;
                ta.style.position = 'fixed';
                ta.style.opacity = '0';
                document.body.appendChild(ta);
                ta.select();
                try { document.execCommand('copy'); done(); } catch (e) {}
                document.body.removeChild(ta);
            }
        };
        pageIdBadge.addEventListener('click', copyPageId);
        pageIdBadge.addEventListener('keydown', function (event) {
            if (event.key === 'Enter' || event.key === ' ') {
                event.preventDefault();
                copyPageId();
            }
        });
    }

    /* 外观变更（配置页保存后 daemon 广播）：把变量写到本页根上，不用刷新。
       默认值与 config_store.APPEARANCE_DEFAULTS / CSS 的 var() 回退一致；字段缺省就删掉变量。 */
    var NM_FONTS = {
        sans: '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif',
        serif: 'Georgia, "Noto Serif CJK SC", "Source Han Serif SC", "Songti SC", SimSun, serif',
        mono: 'ui-monospace, "Cascadia Mono", "SF Mono", "Segoe UI Mono", Menlo, Consolas, monospace'
    };
    function fontOf(v) { return NM_FONTS[v] || v; }
    window.NM_APPLY_APPEARANCE = function (ap) {
        ap = ap || {};
        var rs = document.documentElement.style;
        function set(name, value) { if (value === undefined || value === null || value === '') rs.removeProperty(name); else rs.setProperty(name, value); }
        set('--nm-font-size', ap.font_size ? ap.font_size + 'px' : undefined);
        set('--nm-line-height', ap.line_height || undefined);
        set('--nm-font-family', ap.font_family ? fontOf(ap.font_family) : undefined);
        set('--nm-content-width', ap.content_width ? ap.content_width + 'px' : undefined);
        set('--nm-code-size', ap.code_size ? ap.code_size + 'px' : undefined);
        set('--nm-code-family', ap.code_family ? fontOf(ap.code_family) : undefined);
        set('--nm-editor-size', ap.editor_size ? ap.editor_size + 'px' : undefined);
        set('--nm-page-bg', ap.bg_color || undefined);
        set('--nm-text-color', ap.text_color || undefined);
        /* 服务时注入的 <style id="nm-appearance"> 带 !important，会压过内联样式：先摘掉它，再以内联生效 */
        var inj = document.getElementById('nm-appearance');
        if (inj) inj.parentNode.removeChild(inj);
        if (ap.bg_color) document.body.style.setProperty('background', 'var(--nm-page-bg)', 'important');
        else document.body.style.removeProperty('background');
        if (ap.text_color) document.body.style.setProperty('color', 'var(--nm-text-color)', 'important');
        else document.body.style.removeProperty('color');
        var cm = window.__nmCM;
        if (cm && cm.refresh) { try { cm.refresh(); } catch (e) {} }
    };
    window.NMPingActive = function () {
        try {
            fetch('/api/client_active', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({client_id: window.NM_CLIENT_ID}),
                keepalive: true
            }).catch(function () {});
        } catch (e) {}
    };
    window.addEventListener('focus', window.NMPingActive);
    document.addEventListener('visibilitychange', function () {
        if (!document.hidden) window.NMPingActive();
    });
    window.NMPingActive();

    var es = null;

    function handleInit(e) {
        try {
            var data = JSON.parse(e.data || '{}');
            if (data && data.client_id && data.client_id !== window.NM_CLIENT_ID) {
                window.NM_CLIENT_ID = data.client_id;
                try { window.name = data.client_id; } catch (err) {}
                updatePageIdBadge(data.client_id);
            }
        } catch (err) {}
    }

    function handleCliView(e) {
        var data;
        try {
            data = JSON.parse(e.data || '{}');
        } catch (err) {
            return;
        }
        if (!(data && data.url)) return;
        /* 同一页面只变 #hash 时页面不会重新加载：内容可能已重建（如 nmr diag 导入
           评注后推送 #nm-review=行），这里显式 reload，让加载时的 hash 处理生效。 */
        try {
            var u = new URL(data.url, window.location.href);
            if (u.pathname === window.location.pathname && u.search === window.location.search) {
                if (window.location.hash !== u.hash) window.location.hash = u.hash;
                window.location.reload();
                return;
            }
        } catch (err) {}
        window.location.href = data.url;
    }

    function openEventStream() {
        closeEventStream();
        try {
            es = new EventSource(
                '/api/events?client_id=' + encodeURIComponent(window.NM_CLIENT_ID) +
                '&path=' + encodeURIComponent(window.location.pathname)
            );
        } catch (e) {
            es = null;
        }
        window.NM_EVENT_SOURCE = es;
        if (es) {
            es.addEventListener('init', handleInit);
            es.addEventListener('cli_view', handleCliView);
            es.addEventListener('appearance_changed', function (e) {
                try { window.NM_APPLY_APPEARANCE(JSON.parse(e.data).appearance); } catch (err) {}
            });
        }
    }

    function closeEventStream() {
        if (!es) return;
        try { es.close(); } catch (e) {}
        es = null;
        window.NM_EVENT_SOURCE = null;
    }

    // An SSE stream never ends by itself.  If it is not closed here, the
    // browser keeps it in the per-host connection pool; after a few page
    // navigations the pool is full and the next page waits tens of seconds.
    window.addEventListener('pagehide', closeEventStream);
    window.addEventListener('pageshow', function (e) {
        if (e.persisted && !es) openEventStream();
    });

    openEventStream();
})();
"""
