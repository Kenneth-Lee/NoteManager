"""Shared browser bootstrap JS for NoteManager pages.

Each browser tab keeps a stable window id in ``window.name`` and maintains one
persistent WebSocket connection (``/api/ws``) to the daemon for its entire
lifetime — including when the tab is hidden or the browser window is minimized.
WebSockets use a separate browser connection pool (200+ per host) so they never
starve HTTP/1.1's 6-connection pool, and server-initiated WebSocket Ping/Pong
frames keep connections alive across background JS timer throttling.
"""

CLIENT_BOOTSTRAP_JS = r"""
(function () {
    var ID_RE = /^[A-Za-z0-9_-]{1,40}$/;
    /* 自动 id：nm- 加十六进制串，daemon 据此区分“匿名可计数窗口”和用户起名字的窗口 */
    function nmRandomId() {
        var rnd = '';
        try {
            if (window.crypto && window.crypto.randomUUID) {
                rnd = window.crypto.randomUUID().replace(/-/g, '').slice(0, 12);
            }
        } catch (e) {}
        if (!rnd) rnd = Math.random().toString(16).slice(2) + Date.now().toString(16);
        return 'nm-' + rnd;
    }

    /* id 的来源由 daemon 在握手时集中仲裁同名冲突：
       - url：daemon 刚签发的新窗口地址（?nm_client_id=），既有同名窗口收到 reid 让出；
       - name：本标签页导航/刷新/恢复继承的 window.name，若撞上其他标签页的在线同名窗口则自己让出；
       - random：新生成的随机窗口 id。 */
    var id = '';
    var idSource = 'random';
    try {
        var params = new URLSearchParams(window.location.search);
        var boot = params.get('nm_client_id');
        if (boot && ID_RE.test(boot)) {
            id = boot;
            idSource = 'url';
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
            if (ID_RE.test(name)) { id = name; idSource = 'name'; }
        } catch (e) {}
    }
    if (!id) id = nmRandomId();
    try { window.name = id; } catch (e) {}
    window.NM_CLIENT_ID = id;

    /* 标签页令牌（docs/窗口管理设计.md §2.2）：加载即从 sessionStorage 读出并立刻删除，
       仅在 pagehide（同标签页换页/刷新）时写回。这样同标签页导航继承同一令牌，而右键“复制标签页”
       或崩溃/卸载页恢复时会拿到全新的令牌，daemon 据此在握手时零延迟区分换页与撞名。 */
    var nmTabToken = '';
    try {
        nmTabToken = sessionStorage.getItem('nm-tab') || '';
        sessionStorage.removeItem('nm-tab');
    } catch (e) {}
    if (!nmTabToken) nmTabToken = nmRandomId();
    function persistTabToken() {
        try { sessionStorage.setItem('nm-tab', nmTabToken); } catch (e) {}
    }

    function _bt(key, params, fallback) {
        return window.NmI18n ? window.NmI18n.t(key, params) : fallback;
    }

    function updatePageIdBadge(value) {
        var badge = document.getElementById('nm-page-id');
        if (!badge) return;
        badge.setAttribute('data-page-id', value);
        badge.removeAttribute('data-i18n');
        badge.removeAttribute('data-i18n-title');
        badge.textContent = _bt('renderer.page_id.label', {id: value}, '页面: ' + value);
        badge.title = _bt(
            'renderer.page_id.title',
            {id: value},
            '页面 ID: ' + value + '（点击复制，可用于 nmr view/search --id）'
        );
    }
    updatePageIdBadge(id);
    if (window.NmI18n && typeof window.NmI18n.onChange === 'function') {
        window.NmI18n.onChange(function () { updatePageIdBadge(window.NM_CLIENT_ID || id); });
    }

    var pageIdBadge = document.getElementById('nm-page-id');
    if (pageIdBadge) {
        var copyPageId = function () {
            var value = pageIdBadge.getAttribute('data-page-id') || window.NM_CLIENT_ID || '';
            if (!value) return;
            var done = function () {
                pageIdBadge.textContent = _bt('renderer.page_id.copied', {id: value}, '已复制: ' + value);
                pageIdBadge.classList.add('copied');
                setTimeout(function () {
                    pageIdBadge.textContent = _bt('renderer.page_id.label', {id: value}, '页面: ' + value);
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

    /* 窗口 id 同时放在标题栏最显眼：nmr: nm-xxxxx — 页面标题。 */
    window.nmSetPageTitle = function (title) {
        if (typeof title === 'string') window.__nmBaseTitle = title;
        if (typeof window.__nmBaseTitle !== 'string') {
            window.__nmBaseTitle = document.title || '';
        }
        var base = window.__nmBaseTitle;
        document.title = 'nmr: ' + window.NM_CLIENT_ID + (base ? ' — ' + base : '');
    };
    window.nmSetPageTitle();
    window.nmCopyWindowId = function () {
        var value = window.NM_CLIENT_ID || '';
        if (!value) return;
        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(value).catch(function () {});
        }
    };

    function nmAdoptId(fresh) {
        window.NM_CLIENT_ID = fresh;
        try { window.name = fresh; } catch (err) {}
        updatePageIdBadge(fresh);
        if (typeof window.nmSetPageTitle === 'function') window.nmSetPageTitle();
    }

    /* 外观变更（配置页保存后 daemon 广播）：重新生成一份 <style id="nm-appearance"> */
    var NM_FONTS = {
        sans: '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif',
        serif: 'Georgia, "Noto Serif CJK SC", "Source Han Serif SC", "Songti SC", SimSun, serif',
        mono: 'ui-monospace, "Cascadia Mono", "SF Mono", "Segoe UI Mono", Menlo, Consolas, monospace'
    };
    var NM_PATTERNS = {
        dots: ['radial-gradient(circle, #8aa0b4 1px, transparent 1.2px)', '22px 22px'],
        grid: ['linear-gradient(#9fb3c8 1px, transparent 1px), linear-gradient(90deg, #9fb3c8 1px, transparent 1px)', '28px 28px'],
        lines: ['linear-gradient(180deg, transparent 97%, #9fb3c8 97%)', '100% 30px'],
        paper: ['radial-gradient(circle at 20% 30%, rgba(160,140,100,.18) 0, transparent 40%), radial-gradient(circle at 75% 70%, rgba(120,140,170,.16) 0, transparent 45%), linear-gradient(180deg, rgba(0,0,0,.025), rgba(0,0,0,0))', '100% 100%']
    };
    window.NM_APPEARANCE_CSS = function (ap) {
        ap = ap || {};
        function fontOf(v) { return NM_FONTS[v] || v; }
        var decl = [];
        if (ap.font_size) decl.push('--nm-font-size:' + ap.font_size + 'px');
        if (ap.line_height) decl.push('--nm-line-height:' + ap.line_height);
        if (ap.font_family) decl.push('--nm-font-family:' + fontOf(ap.font_family));
        if (ap.content_width) decl.push('--nm-content-width:' + ap.content_width + 'px');
        if (ap.code_size) decl.push('--nm-code-size:' + ap.code_size + 'px');
        if (ap.code_family) decl.push('--nm-code-family:' + fontOf(ap.code_family));
        if (ap.editor_size) decl.push('--nm-editor-size:' + ap.editor_size + 'px');
        if (ap.bg_color) decl.push('--nm-page-bg:' + ap.bg_color);
        if (ap.text_color) decl.push('--nm-text-color:' + ap.text_color);
        var css = decl.length ? ':root{' + decl.join(';') + ';}' : '';
        if (ap.bg_color) css += 'body{background:var(--nm-page-bg) !important;}';
        if (ap.text_color) css += 'body{color:var(--nm-text-color);}.nm-content{color:var(--nm-text-color);}';
        var layers = [], size = '';
        if (ap.bg_image === 'uploaded') layers.push('url(/api/appearance_bg?v=' + (ap.bg_v || 0) + ') center/cover no-repeat');
        if (NM_PATTERNS[ap.bg_pattern]) { layers.push(NM_PATTERNS[ap.bg_pattern][0]); size = 'background-size:' + NM_PATTERNS[ap.bg_pattern][1] + ';'; }
        if (layers.length) css += "body::before{content:'';position:fixed;inset:0;z-index:-1;pointer-events:none;background:" + layers.join(',') + ';' + size + 'opacity:' + (ap.bg_opacity || 0.4) + ';}';
        return css;
    };
    window.NM_APPLY_APPEARANCE = function (ap) {
        var css = window.NM_APPEARANCE_CSS(ap);
        var oldLink = document.getElementById('nm-appearance-theme');
        if (oldLink) oldLink.parentNode.removeChild(oldLink);
        var theme = ap && ap.theme;
        if (theme === 'modern' || theme === 'paper') {
            var prefix = '/p/0/';
            var links = document.querySelectorAll('link[rel="stylesheet"]');
            for (var li = 0; li < links.length; li++) {
                var mm = String(links[li].href || '').match(/^(.*\/)_static\/notemanager\.css/);
                if (mm) { prefix = mm[1].replace(/^https?:\/\/[^/]+/, ''); break; }
            }
            var lk = document.createElement('link'); lk.id = 'nm-appearance-theme'; lk.rel = 'stylesheet';
            lk.href = prefix + '_static/notemanager-theme-' + theme + '.css';
            document.head.appendChild(lk);
        }
        var old = document.getElementById('nm-appearance');
        if (old) old.parentNode.removeChild(old);
        document.body.style.removeProperty('background');
        document.body.style.removeProperty('color');
        if (css) {
            var st = document.createElement('style'); st.id = 'nm-appearance'; st.textContent = css;
            document.head.appendChild(st);
        }
        var cm = window.__nmCM;
        if (cm && cm.refresh) { try { cm.refresh(); } catch (e) {} }
    };

    var ws = null;
    var nmUnloading = false;
    var nmInitialConnect = true;
    var nmStreamOpenedAt = 0;
    var nmPageLoadedAt = Date.now();
    var reconnectTimer = null;
    var reconnectAttempts = 0;

    function sendUpstream(payload) {
        if (!ws || ws.readyState !== 1) return false;
        try {
            ws.send(JSON.stringify(payload));
            return true;
        } catch (e) {
            return false;
        }
    }

    /* 未保存修改（__nmDirty）通过属性拦截器实时经 WebSocket 上报给 daemon：
       编辑器变脏或保存变干净的当场即同步，消除复用选窗时的状态滞后。 */
    var nmDirtyVal = !!(window.__nmDirty);
    function nmDirty() { return nmDirtyVal; }
    try {
        Object.defineProperty(window, '__nmDirty', {
            configurable: true,
            enumerable: true,
            get: function () { return nmDirtyVal; },
            set: function (v) {
                var next = !!v;
                if (next !== nmDirtyVal) {
                    nmDirtyVal = next;
                    sendUpstream({type: 'dirty', dirty: next});
                }
            }
        });
    } catch (e) {}

    /* 事件总线：功能脚本统一经 NM_ON_EVENT（及兼容别名 NM_ON_SSE）订阅服务端事件；
       底层同时挂载标准 EventTarget 到 NM_EVENT_SOURCE，重连换 WebSocket 实例不丢监听。 */
    var eventListeners = {};
    var eventBus = null;
    try {
        if (typeof EventTarget === 'function') eventBus = new EventTarget();
    } catch (e) {}
    if (!eventBus) {
        eventBus = {
            addEventListener: function (type, fn) {
                (eventListeners[type] = eventListeners[type] || []).push(fn);
            },
            dispatchEvent: function (ev) {
                var list = eventListeners[ev && ev.type] || [];
                list.forEach(function (fn) { try { fn(ev); } catch (err) {} });
                return true;
            }
        };
    }
    window.NM_EVENT_BUS = eventBus;
    window.NM_EVENT_SOURCE = eventBus;
    window.NM_ON_EVENT = function (type, fn) {
        eventBus.addEventListener(type, fn);
    };
    window.NM_ON_SSE = window.NM_ON_EVENT;
    window.NM_DISPATCH_EVENT = function (type, payload) {
        var serialized = JSON.stringify(payload || {});
        var ev = null;
        try {
            ev = new MessageEvent(type, {data: serialized});
        } catch (e) {
            ev = {type: type, data: serialized};
        }
        eventBus.dispatchEvent(ev);
    };

    function handleInit(e) {
        try {
            var data = JSON.parse(e.data || '{}');
            if (data && data.client_id && data.client_id !== window.NM_CLIENT_ID) {
                nmAdoptId(data.client_id);
            }
            idSource = 'name';
            if (data && data.details && data.directories) {
                var p = (window.NM_PROFILE || {}).project_num;
                var dir = data.directories[p];
                var det = dir && data.details[dir];
                var lb = det && det.last_build;
                var seq = det && det.build_seq;
                var mine = (window.NM_PROFILE || {}).build_seq;
                var mark = 'nm-reloaded-for';
                var seen = '';
                try { seen = sessionStorage.getItem(mark) || ''; } catch (err) {}
                if (typeof seq === 'number' && typeof mine === 'number' && mine > 0) {
                    if (seq > mine && seen !== String(seq)) {
                        try { sessionStorage.setItem(mark, String(seq)); } catch (err) {}
                        persistTabToken();
                        location.reload(); return;
                    }
                } else {
                    var ts = lb ? Date.parse(String(lb).replace(' ', 'T')) : NaN;
                    if (!isNaN(ts) && nmStreamOpenedAt && Date.now() - nmPageLoadedAt > 5000 && ts > nmPageLoadedAt) {
                        persistTabToken();
                        location.reload(); return;
                    }
                }
            }
        } catch (err) {}
    }

    function handleReid(e) {
        try {
            var data = JSON.parse(e.data || '{}');
            if (data && data.client_id && ID_RE.test(data.client_id)) {
                idSource = 'name';
                nmAdoptId(data.client_id);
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
        persistTabToken();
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

    function handleCliSearchFallback(e) {
        if (document.getElementById('nm-search')) return;
        var data;
        try {
            data = JSON.parse(e.data || '{}');
        } catch (err) {
            return;
        }
        if (!data) return;
        persistTabToken();
        try { sessionStorage.setItem('nm-sidebar-view', 'results'); } catch (err) {}
        if (data.open_url) {
            window.location.href = data.open_url;
            return;
        }
        if (!data.query) return;
        var project = (data.project !== undefined && data.project !== null) ? data.project : 0;
        var sidParam = data.sid ? '&nm_sid=' + encodeURIComponent(data.sid) : '';
        window.location.href = '/p/' + project + '/?q=' + encodeURIComponent(data.query) + '&nm_search=1&nm_auto=1' + sidParam;
    }

    window.NM_ON_EVENT('init', handleInit);
    window.NM_ON_EVENT('reid', handleReid);
    window.NM_ON_EVENT('cli_view', handleCliView);
    window.NM_ON_EVENT('cli_search', handleCliSearchFallback);
    window.NM_ON_EVENT('appearance_changed', function (e) {
        try { window.NM_APPLY_APPEARANCE(JSON.parse(e.data).appearance); } catch (err) {}
    });

    function scheduleReconnect() {
        if (nmUnloading || reconnectTimer) return;
        var delay = Math.min(5000, 500 * Math.pow(2, Math.min(4, reconnectAttempts++)));
        reconnectTimer = setTimeout(function () {
            reconnectTimer = null;
            openSocket();
        }, delay);
    }

    function closeSocket() {
        if (!ws) return;
        var old = ws;
        ws = null;
        window.NM_WS = null;
        old.onopen = null;
        old.onmessage = null;
        old.onerror = null;
        old.onclose = null;
        try { old.close(1000, 'pagehide'); } catch (e) {}
    }

    function openSocket() {
        if (nmUnloading) return;
        var proto = window.location.protocol;
        if (proto !== 'http:' && proto !== 'https:') return;
        if (typeof WebSocket !== 'function') return;
        if (reconnectTimer) { clearTimeout(reconnectTimer); reconnectTimer = null; }
        closeSocket();

        var src = nmInitialConnect ? idSource : 'name';
        nmInitialConnect = false;
        nmStreamOpenedAt = Date.now();
        var wsProto = proto === 'https:' ? 'wss:' : 'ws:';
        var url = wsProto + '//' + window.location.host + '/api/ws' +
            '?client_id=' + encodeURIComponent(window.NM_CLIENT_ID) +
            '&src=' + encodeURIComponent(src) +
            '&tab=' + encodeURIComponent(nmTabToken) +
            '&path=' + encodeURIComponent(window.location.pathname) +
            '&dirty=' + (nmDirty() ? '1' : '0');
        var sock;
        try {
            sock = new WebSocket(url);
        } catch (e) {
            scheduleReconnect();
            return;
        }
        ws = sock;
        window.NM_WS = sock;
        var wasOpen = false;
        sock.onopen = function () {
            wasOpen = true;
            reconnectAttempts = 0;
        };
        sock.onmessage = function (ev) {
            var msg = null;
            try { msg = JSON.parse(ev.data || 'null'); } catch (e) { return; }
            if (!msg || typeof msg.event !== 'string') return;
            var payload = (msg.data && typeof msg.data === 'object') ? msg.data : {};
            if ((msg.event === 'cli_view' || msg.event === 'cli_search') && payload.request_id) {
                sendUpstream({type: 'ack', request_id: payload.request_id});
            }
            window.NM_DISPATCH_EVENT(msg.event, payload);
        };
        sock.onerror = function () {};
        sock.onclose = function () {
            if (ws === sock) {
                ws = null;
                window.NM_WS = null;
            }
            if (nmUnloading) return;
            if (wasOpen) {
                try { eventBus.dispatchEvent(new Event('error')); } catch (e) {}
            }
            scheduleReconnect();
        };
    }

    window.NMPingActive = function () {
        if (!sendUpstream({type: 'active', dirty: nmDirty()})) {
            if (!nmUnloading && (!ws || (ws.readyState !== 0 && ws.readyState !== 1))) {
                openSocket();
            }
        }
    };
    window.addEventListener('focus', window.NMPingActive);
    document.addEventListener('visibilitychange', function () {
        if (!document.hidden) window.NMPingActive();
    });

    window.addEventListener('pagehide', function () {
        nmUnloading = true;
        if (reconnectTimer) { clearTimeout(reconnectTimer); reconnectTimer = null; }
        persistTabToken();
        closeSocket();
    });
    window.addEventListener('pageshow', function (e) {
        if (e.persisted) {
            nmUnloading = false;
            try { sessionStorage.removeItem('nm-tab'); } catch (err) {}
            if (!ws) openSocket();
        }
    });

    openSocket();
})();
"""
