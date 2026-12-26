"""Shared browser bootstrap JS for NoteManager pages.

Each browser tab keeps a stable client id in ``window.name``.  The id survives
same-tab navigation/reload but is not shared with tabs opened from the page,
which is what the daemon uses to distinguish the main page from secondary
pages.  Background tabs drop their SSE stream (per-host connection limit); they
announce that to the daemon (``/api/client_sleep`` before dropping,
``/api/client_gone`` on pagehide) so the daemon can tell "tab in background"
from "tab closed" and queue commands addressed to them by id instead of opening
a second tab with the same id.
"""

CLIENT_BOOTSTRAP_JS = r"""
(function () {
    var ID_RE = /^[A-Za-z0-9_-]{1,40}$/;
    /* 自动 id：nm- 加十六进制串，daemon 据此区分“匿名窗口”和用户起名字的窗口 */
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
    /* id 的来源决定撞名时谁让步：url（daemon 刚发出的新窗口地址）——已有的同名窗口让出；
       name（本标签页导航/重载/恢复带来的 window.name）——自己让出。 */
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

    /* 窗口 id 同时放在标题栏最显眼：nmr: nm-xxxxx — 页面标题。
       页面头部的 badge 只负责复制；标题刷新（保存后改标题）走同一个入口。 */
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

    /* 外观变更（配置页保存后 daemon 广播）：重新生成一份 <style id="nm-appearance">（和服务时注入的
       同一套规则），替换页面里旧的那份——两边永远一致。默认值与 config_store.APPEARANCE_DEFAULTS 一致。 */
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
        /* 全局主题：换一个 <link id="nm-appearance-theme">，放在最后一张样式表之后（覆盖工程自己链接的主题） */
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
    /* 未保存修改（nm-editor.js 的 __nmDirty）随每次信标报给 daemon：复用窗口时跳过有未保存修改的
       （beforeunload 会拦住导航，后台标签页的确认框还会推迟到切回去才弹）。 */
    function nmDirty() { return !!(window.__nmDirty); }
    window.NMPingActive = function () {
        try {
            fetch('/api/client_active', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({client_id: window.NM_CLIENT_ID, dirty: nmDirty()}),
                keepalive: true
            }).catch(function () {});
        } catch (e) {}
    };
    /* 页面转入后台 / 关闭时告诉 daemon。daemon 只看得到 SSE 连接，分不清“标签页在后台”和
       “标签页已关闭”：--new tmp / --id tmp 曾因为 tmp 在后台（不持有 SSE）而被当成页面不存在，
       另开一个同样叫 tmp 的标签页。转入后台前先登记，daemon 就把发给它的事件排队，回前台重连时
       下发；离开页面（关闭或导航）时撤销登记。
       登记不能只靠 pagehide 撤销：整窗关闭、崩溃、daemon 重启期间的关闭都送不出信标，登记会一直
       留着，--new tmp 从此“排队”给一个不存在的窗口。所以后台窗口每 30 秒发一次心跳（浏览器把后台
       定时器节流到一分钟一次也够用），daemon 只保留 3 分钟内有过心跳的登记，没心跳的就当窗口已经
       关了，--new tmp 会直接开新窗口。 */
    var nmAsleep = false;
    var nmHeartbeat = null;
    function startHeartbeat() {
        if (nmHeartbeat) return;
        nmHeartbeat = setInterval(function () { window.NMSleep(); }, 30000);
    }
    function stopHeartbeat() {
        if (!nmHeartbeat) return;
        clearInterval(nmHeartbeat);
        nmHeartbeat = null;
    }
    window.NMSleep = function () {
        nmAsleep = true;
        try {
            fetch('/api/client_sleep', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({client_id: window.NM_CLIENT_ID, path: window.location.pathname, dirty: nmDirty()}),
                keepalive: true
            }).catch(function () {});
        } catch (e) {}
    };
    window.NMGone = function () {
        /* 只在登记过后台时才需要撤销：在线页面关闭时 daemon 看到连接断开就够了 */
        if (!nmAsleep) return;
        nmAsleep = false;
        try {
            fetch('/api/client_gone', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({client_id: window.NM_CLIENT_ID}),
                keepalive: true
            }).catch(function () {});
        } catch (e) {}
    };
    window.addEventListener('focus', window.NMPingActive);
    /* 浏览器对同一主机只给有限条连接（Firefox 6 条），每页一条 SSE 会把它们占满：开到第六七个
       标签页后新页面就一直“正在传输数据”。后台标签页不持有 SSE（断开 = 页面离线，daemon 的主页面
       选举本来就能处理），回到前台再连；重连时若工程在后台期间重建过，就整页刷新补上。
       断开前先发后台信标（NMSleep），让 daemon 知道页面还在。 */
    var nmStreamOpenedAt = 0, nmPageLoadedAt = Date.now(), nmHideTimer = null;
    document.addEventListener('visibilitychange', function () {
        if (document.hidden) {
            if (nmHideTimer) clearTimeout(nmHideTimer);
            nmHideTimer = setTimeout(function () {
                window.NMSleep();
                startHeartbeat();
                closeEventStream();
                nmHideTimer = null;
            }, 300);
            return;
        }
        if (nmHideTimer) { clearTimeout(nmHideTimer); nmHideTimer = null; }
        stopHeartbeat();
        window.NMPingActive();
        if (!es) openEventStream();
    });
    window.NMPingActive();

    var es = null;

    function handleInit(e) {
        try {
            var data = JSON.parse(e.data || '{}');
            /* “页面比产物旧”的两种情形，都拿构建序号判断（builder 文件头“构建序号”）：
               页面 Profile 的 build_seq 是产出这份 HTML 的那次构建，init 下发的 status.json
               build_seq 是工程最近一次完成的构建；工程的号更大 = 页面可能旧：
               1) 后台标签页不持有 SSE，后台期间错过的重建在回来重连时在这里补刷；
               2) 保存后紧接着 reload 偶发拿到浏览器的旧副本，再刷一次就对了。
               新产物与 status 同号，不会再刷。以前拿 built_at 和 last_build 比时间，两者
               天然相差整个索引重建的耗时（大工程两秒以上），刚加载的页面每次都被当成旧的
               连刷两遍。每个序号只刷一次（sessionStorage 记号），防循环。
               没有 build_seq 的旧产物：只保留情形 1) 的时间比较。 */
            if (data && data.details && data.directories) {
                var p = (window.NM_PROFILE || {}).project_num;
                var dir = data.directories[p];
                var det = dir && data.details[dir];
                var lb = det && det.last_build;
                var seq = det && det.build_seq;
                var mine = (window.NM_PROFILE || {}).build_seq;
                var mark = 'nm-reloaded-for';
                var seen = '';
                try { seen = sessionStorage.getItem(mark) || ''; } catch (e) {}
                if (typeof seq === 'number' && typeof mine === 'number' && mine > 0) {
                    if (seq > mine && seen !== String(seq)) {
                        try { sessionStorage.setItem(mark, String(seq)); } catch (e) {}
                        location.reload(); return;
                    }
                } else {
                    var ts = lb ? Date.parse(String(lb).replace(' ', 'T')) : NaN;
                    if (!isNaN(ts) && nmStreamOpenedAt && Date.now() - nmPageLoadedAt > 5000 && ts > nmPageLoadedAt) {
                        location.reload(); return;
                    }
                }
            }
            if (data && data.client_id && data.client_id !== window.NM_CLIENT_ID) {
                window.NM_CLIENT_ID = data.client_id;
                try { window.name = data.client_id; } catch (err) {}
                updatePageIdBadge(data.client_id);
                if (typeof window.nmSetPageTitle === 'function') window.nmSetPageTitle();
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

    /* 功能脚本对 SSE 的监听登记在这里（NM_ON_SSE），而不是各自绑在加载时的那个
       EventSource 对象上：后台标签页回前台时 openEventStream 会换一个新对象，直接绑旧对象的
       监听在切过一次标签页后就再也收不到 build_complete / cli_search。 */
    var sseListeners = {};
    window.NM_ON_SSE = function (type, fn) {
        (sseListeners[type] = sseListeners[type] || []).push(fn);
        if (es) es.addEventListener(type, fn);
    };
    /* 平台自己的监听也走登记表：重连换 EventSource 对象后一样重新挂上；中转来的事件
       （下面的 NM_DISPATCH_EVENT）和 SSE 来的事件用同一批处理器。 */
    window.NM_ON_SSE('init', handleInit);
    window.NM_ON_SSE('cli_view', handleCliView);
    window.NM_ON_SSE('appearance_changed', function (e) {
        try { window.NM_APPLY_APPEARANCE(JSON.parse(e.data).appearance); } catch (err) {}
    });

    /* 同源窗口间中转（docs/窗口管理设计.md §2.4）：后台窗口不持有 SSE，daemon 够不着它；daemon 把
       发给后台窗口的事件经 SSE cli_relay 送到每个在线窗口，在线窗口原样广播到 BroadcastChannel，
       目标窗口（在后台）收到后按同样的事件处理器执行——自己导航自己不需要用户手势，也不会被
       带到前台。中转失败（没有在线窗口、标签页被浏览器丢弃）由 daemon 的排队兜底。 */
    var nmChannel = null;
    try { nmChannel = new BroadcastChannel('nm-windows'); } catch (e) { nmChannel = null; }
    var nmSeenRequests = [];
    window.NM_DISPATCH_EVENT = function (type, payload) {
        var listeners = sseListeners[type] || [];
        var ev = {data: JSON.stringify(payload || {})};
        listeners.forEach(function (fn) { try { fn(ev); } catch (err) {} });
    };
    function handleRelayedMessage(m) {
        if (!m || !m.target || m.target !== window.NM_CLIENT_ID) return;
        if (m.event !== 'cli_view' && m.event !== 'cli_search') return;
        if (m.request_id) {
            /* 每个在线窗口都会广播一遍：同一条事件只处理一次 */
            if (nmSeenRequests.indexOf(m.request_id) >= 0) return;
            nmSeenRequests.push(m.request_id);
            if (nmSeenRequests.length > 20) nmSeenRequests.shift();
        }
        var payload = m.data || {};
        if (payload.url) {
            try {
                if (new URL(payload.url, window.location.href).origin !== window.location.origin) return;
            } catch (err) { return; }
        }
        window.NM_DISPATCH_EVENT(m.event, payload);
    }
    /* 同一 id 只能有一个窗口。daemon 的登记只能证明“最近有过心跳”，分不清“同名窗口还活着但
       够不着”（机器刚休眠醒来、所有 nmr 窗口都在后台）和“已经没了”：前者会让 --new tmp 多开一个
       叫 tmp 的窗口，被浏览器丢弃后又恢复的旧标签页也会回来抢 id。页面加载时在频道里声明自己的 id：
       - 声明来自 url（daemon 刚发的新窗口地址）：已有的同名窗口让出，把自己改成自动 id；
       - 声明来自 name（本标签页导航/恢复带来的）：声明者让出，改成自动 id。
       同一标签页的前一页不算别人（sessionStorage 里的标签页令牌），自己导航给自己不会触发。 */
    var nmTabToken = '';
    try {
        nmTabToken = sessionStorage.getItem('nm-tab') || '';
        if (!nmTabToken) { nmTabToken = nmRandomId(); sessionStorage.setItem('nm-tab', nmTabToken); }
    } catch (e) {}
    function nmAdoptId(fresh) {
        window.NM_CLIENT_ID = fresh;
        try { window.name = fresh; } catch (err) {}
        updatePageIdBadge(fresh);
        if (typeof window.nmSetPageTitle === 'function') window.nmSetPageTitle();
    }
    var nmClaimed = false;
    function handleChannelMessage(m) {
        if (m && m.kind === 'nm_claim') {
            if (!m.id || m.tab === nmTabToken || m.id !== window.NM_CLIENT_ID) return;
            if (!nmChannel) return;
            try { nmChannel.postMessage({kind: 'nm_claimed', id: m.id, tab: nmTabToken}); } catch (err) { return; }
            if (m.src !== 'url') return;                 /* 对方让出，我只回答 */
            var old = window.NM_CLIENT_ID;
            nmAdoptId(nmRandomId());
            if (es) { openEventStream(); return; }       /* 在线：以新 id 重连 */
            try {                                        /* 在后台：撤销旧登记、登记新 id */
                fetch('/api/client_gone', {method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({client_id: old}), keepalive: true}).catch(function () {});
            } catch (err) {}
            window.NMSleep();
            return;
        }
        if (m && m.kind === 'nm_claimed' && m.id === window.NM_CLIENT_ID) { nmClaimed = true; return; }
        handleRelayedMessage(m);
    }
    if (nmChannel) {
        nmChannel.onmessage = function (e) { handleChannelMessage(e.data); };
        window.NM_ON_SSE('cli_relay', function (e) {
            var m = null;
            try { m = JSON.parse(e.data || 'null'); } catch (err) { return; }
            if (!m || !m.target) return;
            if (m.target === window.NM_CLIENT_ID) { handleRelayedMessage(m); return; }
            nmChannel.postMessage(m);
        });
    }

    function openEventStream() {
        nmStreamOpenedAt = Date.now();
        /* 重连即回到在线状态：daemon 在登记时撤销后台记录并下发排队事件 */
        nmAsleep = false;
        stopHeartbeat();
        closeEventStream();
        try {
            es = new EventSource(
                '/api/events?client_id=' + encodeURIComponent(window.NM_CLIENT_ID) +
                '&path=' + encodeURIComponent(window.location.pathname) +
                '&dirty=' + (nmDirty() ? '1' : '0')
            );
        } catch (e) {
            es = null;
        }
        window.NM_EVENT_SOURCE = es;
        if (es) {
            Object.keys(sseListeners).forEach(function (type) {
                sseListeners[type].forEach(function (fn) { es.addEventListener(type, fn); });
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
    window.addEventListener('pagehide', function () {
        stopHeartbeat();
        closeEventStream();
        /* 离开页面（关闭标签页、导航到别处、进 bfcache）：登记过后台的窗口撤销登记，否则 daemon
           会一直以为它还在后台——被中转复用的后台窗口就是这样离开的，它不经过回前台。进了
           bfcache 的页面被“后退”回来时会重连并以原 id 重新登记，这条记录不必留着。 */
        window.NMGone();
    });
    window.addEventListener('pageshow', function (e) {
        if (e.persisted && !es) openEventStream();
    });

    /* 在后台标签页里打开的页面（如中键/新标签页打开引用）：一开始就是 hidden，不会有 visibilitychange，
       所以这里就不连，并直接登记为后台页面（这样 --new ID / --id ID 也能找到它）；回到前台再连。 */
    function nmConnect() {
        if (!document.hidden) openEventStream();
        else { window.NMSleep(); startHeartbeat(); }
    }
    if (!nmChannel || idSource === 'random') { nmConnect(); }
    else {
        /* 有 id 可撞：先声明，等 300ms 看有没有同名窗口（让出或让自己让出），再以最终的 id 连接 */
        try { nmChannel.postMessage({kind: 'nm_claim', id: window.NM_CLIENT_ID, tab: nmTabToken, src: idSource}); } catch (e) {}
        setTimeout(function () {
            if (nmClaimed && idSource !== 'url') nmAdoptId(nmRandomId());
            nmConnect();
        }, 300);
    }
})();
"""
