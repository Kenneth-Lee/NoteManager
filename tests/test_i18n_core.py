"""多语言（i18n）阶段一底座测试：语言解析优先级、双端词典完备性、即时配置与服务期注入。"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import notemanager.daemon as daemon_mod
import notemanager.web as web_mod
from notemanager import config_store, i18n
from notemanager.daemon import NoteManagerDaemon


@pytest.fixture
def config_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(daemon_mod, "HOME_NM_DIR", home)
    monkeypatch.setattr(daemon_mod, "CONFIG_FILE", home / "config.json")
    monkeypatch.setattr(daemon_mod, "CONFIG_BACKUP_FILE", home / "config.json.bak")
    monkeypatch.setattr(daemon_mod, "DAEMON_FILE", home / "daemon.json")
    return home


def test_language_resolution_precedence():
    """优先级：NMR_LANG -> configured ('zh'|'en') -> OS locale -> Accept-Language -> 'en'。"""
    # 1. NMR_LANG 最高优先
    assert i18n.resolve_language("en", env={"NMR_LANG": "zh", "LANG": "en_US.UTF-8"}) == "zh"
    assert i18n.resolve_language("zh", env={"NMR_LANG": "en_US", "LANG": "zh_CN.UTF-8"}) == "en"

    # 2. 显式配置优先于系统 locale 与 Accept-Language
    assert i18n.resolve_language("en", env={"LANG": "zh_CN.UTF-8"}, accept_language="zh-CN,zh;q=0.9") == "en"
    assert i18n.resolve_language("zh-CN", env={"LANG": "en_US.UTF-8"}, accept_language="en-US") == "zh"

    # 3. auto 模式：识别系统 locale（zh* -> zh，其余明确 locale -> en）
    assert i18n.resolve_language("auto", env={"LC_ALL": "zh_CN.UTF-8", "LANG": "en_US.UTF-8"}) == "zh"
    assert i18n.resolve_language("auto", env={"LC_MESSAGES": "en_GB.UTF-8", "LANG": "zh_CN.UTF-8"}) == "en"
    assert i18n.resolve_language("auto", env={"LANG": "fr_FR.UTF-8"}, accept_language="zh-CN") == "en"

    # 4. 系统 locale 为空或 C/POSIX 时，参考 HTTP Accept-Language（含 q 权重）
    assert i18n.resolve_language(
        "auto",
        env={"LANG": "C.UTF-8"},
        accept_language="en;q=0.7, zh-CN;q=0.9",
    ) == "zh"
    assert i18n.resolve_language(
        "auto",
        env={"LANG": "POSIX"},
        accept_language="en-US,en;q=0.9,zh-CN;q=0.8",
    ) == "en"

    # 5. 完全未知环境统一回退 en
    assert i18n.resolve_language("auto", env={"LANG": "C"}, accept_language=None) == "en"
    assert i18n.resolve_language(None, env={}, accept_language="") == "en"


def test_python_catalogs_are_complete_and_placeholders_match():
    """机械校验 Python 所有词条必须同时含非空 zh/en，且两侧 {占位符} 集合完全一致。"""
    catalogs = i18n.all_catalogs()
    assert set(catalogs.keys()) == {"cli", "daemon", "web", "renderer"}
    total = 0
    for domain, table in catalogs.items():
        assert table, f"domain {domain} should not be empty"
        for key, entry in table.items():
            total += 1
            assert isinstance(entry, dict), f"{domain}:{key} must map to dict"
            for lang in i18n.SUPPORTED_LANGS:
                val = entry.get(lang)
                assert isinstance(val, str) and val.strip(), f"{domain}:{key} missing '{lang}'"
            zh_ph = i18n.extract_placeholders(entry["zh"])
            en_ph = i18n.extract_placeholders(entry["en"])
            assert zh_ph == en_ph, f"{domain}:{key} placeholder mismatch: zh={zh_ph} vs en={en_ph}"
    assert total >= 10


@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_frontend_nm_i18n_catalog_and_dom_runtime():
    """机械校验 nm-i18n.js 词典双语完备性，并测试 t() / applyDom() / setLanguage() / onChange()。"""
    js_path = Path("notemanager/renderer/assets/nm-i18n.js").resolve()
    chk = subprocess.run(["node", "--check", str(js_path)], capture_output=True, text=True)
    assert chk.returncode == 0, chk.stderr

    probe = f"""
const fs = require('fs');
const code = fs.readFileSync({json.dumps(str(js_path))}, 'utf8');
const htmlEl = {{
  attrs: {{ lang: 'zh-CN' }},
  getAttribute(k) {{ return this.attrs[k]; }},
  setAttribute(k, v) {{ this.attrs[k] = v; }}
}};
const btn = {{
  textContent: '复制',
  attrs: {{
    'data-i18n': 'renderer.code.copy',
    'data-i18n-title': 'web.config.language.label',
    'data-i18n-aria-label': 'renderer.tab.source'
  }},
  getAttribute(k) {{ return this.attrs[k] || null; }},
  setAttribute(k, v) {{ this.attrs[k] = v; }}
}};
global.window = {{ NM_LANG: 'zh' }};
global.document = {{
  readyState: 'complete',
  documentElement: htmlEl,
  querySelectorAll() {{ return [btn]; }}
}};
eval(code);

const api = global.window.NmI18n;
const cat = api.catalog;
const phRe = /\\{{([a-zA-Z_][a-zA-Z0-9_]*)\\}}/g;
for (const [k, entry] of Object.entries(cat)) {{
  if (!entry || typeof entry.zh !== 'string' || !entry.zh.trim() || typeof entry.en !== 'string' || !entry.en.trim()) {{
    throw new Error('Incomplete JS catalog entry: ' + k);
  }}
  const zhPh = [...new Set([...entry.zh.matchAll(phRe)].map(m => m[1]))].sort().join(',');
  const enPh = [...new Set([...entry.en.matchAll(phRe)].map(m => m[1]))].sort().join(',');
  if (zhPh !== enPh) throw new Error('Placeholder mismatch in JS catalog: ' + k);
}}

api.register({{ 'test.greet': {{ zh: '你好 {{name}}', en: 'Hello {{name}}' }} }});
const events = [];
api.onChange(l => events.push(l));
const out = {{
  lang0: api.lang,
  btnZh: btn.textContent,
  greetZh: api.t('test.greet', {{ name: 'NMR' }}),
}};
api.setLanguage('en');
out.lang1 = api.lang;
out.docLang1 = htmlEl.attrs.lang;
out.btnEn = btn.textContent;
out.titleEn = btn.attrs.title;
out.ariaEn = btn.attrs['aria-label'];
out.greetEn = api.t('test.greet', {{ name: 'NMR' }});
out.events = events;
console.log(JSON.stringify(out));
"""
    proc = subprocess.run(["node", "-e", probe], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout.strip())
    assert data == {
        "lang0": "zh",
        "btnZh": "复制",
        "greetZh": "你好 NMR",
        "lang1": "en",
        "docLang1": "en",
        "btnEn": "Copy",
        "titleEn": "UI Language",
        "ariaEn": "Source",
        "greetEn": "Hello NMR",
        "events": ["en"],
    }


@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_all_frontend_js_module_catalogs_complete_and_placeholders_match():
    """机械校验所有前端交互模块（nm-*.js）注册到 NmI18n 的词条完备且占位符一致。"""
    assets_dir = Path("notemanager/renderer/assets").resolve()
    # nm-overview.js keys live directly in nm-i18n.js base catalog
    skip = {"nm-i18n.js", "nm-icons.js", "nm-table-rich.js", "nm-overview.js"}
    module_files = sorted(
        p for p in assets_dir.glob("nm-*.js") if p.name not in skip
    )
    assert len(module_files) == 20

    probe = f"""
const fs = require('fs');
const vm = require('vm');
const assetsDir = {json.dumps(str(assets_dir))};
const files = {json.dumps([p.name for p in module_files])};

function makeEl() {{
  return new Proxy({{
    style: {{}},
    classList: {{ add(){{}}, remove(){{}}, toggle(){{}}, contains(){{ return false; }} }},
    dataset: {{}},
    children: [],
    childNodes: [],
    textContent: '',
    innerHTML: '',
    getAttribute(k) {{ return k === 'lang' ? 'en' : null; }},
    setAttribute() {{}},
    removeAttribute() {{}},
    hasAttribute() {{ return false; }},
    appendChild(c) {{ return c; }},
    removeChild() {{}},
    insertBefore(c) {{ return c; }},
    addEventListener() {{}},
    removeEventListener() {{}},
    querySelector() {{ return null; }},
    querySelectorAll() {{ return []; }},
    closest() {{ return null; }},
    focus() {{}},
    select() {{}},
    click() {{}},
    getBoundingClientRect() {{ return {{ left: 0, top: 0, width: 100, height: 20, right: 100, bottom: 20 }}; }}
  }}, {{
    get(t, p) {{ return p in t ? t[p] : () => null; }}
  }});
}}

const docEl = makeEl();
const doc = {{
  readyState: 'loading',
  documentElement: docEl,
  body: makeEl(),
  head: makeEl(),
  createElement: () => makeEl(),
  createElementNS: () => makeEl(),
  createTextNode: (s) => ({{ textContent: s }}),
  createDocumentFragment: () => makeEl(),
  getElementById: () => null,
  querySelector: () => null,
  querySelectorAll: () => [],
  addEventListener: () => {{}},
  removeEventListener: () => {{}},
}};
const win = {{
  NM_LANG: 'en',
  NM_PROFILE: {{ flavor: 'project', project_num: 0 }},
  document: doc,
  navigator: {{ language: 'en-US', clipboard: {{ writeText: () => Promise.resolve() }} }},
  location: {{ href: 'http://127.0.0.1:19833/p/0/index.html', origin: 'http://127.0.0.1:19833', pathname: '/p/0/index.html', search: '', hash: '', reload() {{}} }},
  localStorage: {{ getItem: () => null, setItem: () => {{}}, removeItem: () => {{}} }},
  sessionStorage: {{ getItem: () => null, setItem: () => {{}}, removeItem: () => {{}} }},
  history: {{ pushState(){{}}, replaceState(){{}} }},
  addEventListener: () => {{}},
  removeEventListener: () => {{}},
  setTimeout: () => 0,
  clearTimeout: () => {{}},
  setInterval: () => 0,
  clearInterval: () => {{}},
  requestAnimationFrame: () => 0,
  getComputedStyle: () => ({{}}),
  matchMedia: () => ({{ matches: false, addEventListener(){{}}, addListener(){{}} }}),
  MutationObserver: function() {{ this.observe = () => {{}}; this.disconnect = () => {{}}; }},
  ResizeObserver: function() {{ this.observe = () => {{}}; this.disconnect = () => {{}}; }},
  DOMParser: function() {{ this.parseFromString = () => ({{ documentElement: makeEl() }}); }},
  URL: URL,
  Element: function() {{}},
  Node: {{ ELEMENT_NODE: 1, TEXT_NODE: 3 }},
  CustomEvent: function(t, o) {{ this.type = t; this.detail = o && o.detail; }},
  Event: function(t) {{ this.type = t; }},
  Image: function() {{}},
  fetch: () => Promise.resolve({{ ok: false, status: 404, json: () => Promise.resolve({{}}), text: () => Promise.resolve('') }}),
  alert: () => {{}},
  confirm: () => false,
  prompt: () => null,
}};
win.window = win;
win.self = win;
const ctx = vm.createContext(Object.assign({{ console, Math, Date, JSON, Object, Array, String, Number, Boolean, RegExp, Error, TypeError, Promise, Map, Set, WeakMap, parseInt, parseFloat, isNaN, isFinite, encodeURIComponent, decodeURIComponent }}, win));

vm.runInContext(fs.readFileSync(assetsDir + '/nm-i18n.js', 'utf8'), ctx, {{ filename: 'nm-i18n.js' }});
const baseCount = Object.keys(win.NmI18n.catalog).length;
const perFile = {{}};
for (const f of files) {{
  const before = Object.keys(win.NmI18n.catalog).length;
  vm.runInContext(fs.readFileSync(assetsDir + '/' + f, 'utf8'), ctx, {{ filename: f }});
  const after = Object.keys(win.NmI18n.catalog).length;
  perFile[f] = after - before;
  if (after <= before) {{
    throw new Error('Module did not register any i18n keys: ' + f);
  }}
}}

const cat = win.NmI18n.catalog;
const phRe = /\\{{([a-zA-Z_][a-zA-Z0-9_]*)\\}}/g;
for (const [k, entry] of Object.entries(cat)) {{
  if (!entry || typeof entry.zh !== 'string' || !entry.zh.trim() || typeof entry.en !== 'string' || !entry.en.trim()) {{
    throw new Error('Incomplete JS catalog entry: ' + k);
  }}
  const zhPh = [...new Set([...entry.zh.matchAll(phRe)].map(m => m[1]))].sort().join(',');
  const enPh = [...new Set([...entry.en.matchAll(phRe)].map(m => m[1]))].sort().join(',');
  if (zhPh !== enPh) {{
    throw new Error(`Placeholder mismatch in JS catalog ${{k}}: zh=[${{zhPh}}] vs en=[${{enPh}}]`);
  }}
}}
console.log(JSON.stringify({{ baseCount, totalCount: Object.keys(cat).length, filesChecked: files.length }}));
"""
    proc = subprocess.run(["node", "-e", probe], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr or proc.stdout
    summary = json.loads(proc.stdout.strip())
    assert summary["filesChecked"] == len(module_files)
    assert summary["totalCount"] > summary["baseCount"] + 350


def test_config_validation_and_live_language_broadcast(config_home, monkeypatch):
    """language 是 LIVE_KEYS：非法值报错拦截，合法值免重启立即生效并广播 language_changed。"""
    monkeypatch.delenv("NMR_LANG", raising=False)
    errors_bad, _ = config_store.validate_config_data({"language": "fr"})
    assert any("language" in e for e in errors_bad)
    errors_type, _ = config_store.validate_config_data({"language": 123})
    assert any("language" in e for e in errors_type)
    errors_ok, _ = config_store.validate_config_data({"language": "en"})
    assert not errors_ok

    (config_home / "config.json").write_text(
        json.dumps({"directories": [], "port": 19832, "web_port": 19833}),
        encoding="utf-8",
    )
    daemon = NoteManagerDaemon(port=19832, web_port=19833)
    events: list[tuple[str, dict]] = []
    monkeypatch.setattr(web_mod, "notify_event", lambda ev, payload=None: events.append((ev, payload or {})))

    res = daemon.save_config_text(
        json.dumps({"directories": [], "port": 19832, "web_port": 19833, "language": "en"})
    )
    assert res["ok"] is True
    assert res["restart_required"] is False
    assert "language" in res["applied"]
    assert res["language"] == "en"
    assert daemon.configured_language() == "en"
    assert daemon.current_language() == "en"
    assert ("language_changed", {"language": "en", "configured": "en"}) in events

    # 切回默认（省略 language 字段即 auto）会同步清除并广播
    events.clear()
    res_auto = daemon.save_config_text(
        json.dumps({"directories": [], "port": 19832, "web_port": 19833})
    )
    assert res_auto["ok"] is True
    assert "language" in res_auto["applied"]
    assert daemon.configured_language() == "auto"
    assert any(ev == "language_changed" and p.get("configured") == "auto" for ev, p in events)


def test_web_page_head_injection_and_config_editor_selector():
    """WebHandler 服务期注入 <html lang=...> 与 window.NM_LANG，且配置页含 #language 选择器。"""
    sample = '<!DOCTYPE html>\n<html lang="zh-CN">\n<head><title>T</title></head>\n<body>ok</body></html>'
    injected_en = web_mod._inject_page_head(sample, lang="en")
    assert '<html lang="en">' in injected_en
    assert '<script id="nm-i18n-boot">window.NM_LANG="en";</script></head>' in injected_en
    # 幂等：重复调用不会注入两份 nm-i18n-boot
    assert web_mod._inject_page_head(injected_en, lang="en").count('id="nm-i18n-boot"') == 1

    injected_zh = web_mod._inject_page_head(sample, lang="zh")
    assert '<html lang="zh-CN">' in injected_zh
    assert 'window.NM_LANG="zh";' in injected_zh

    cfg_html = web_mod._render_config_editor()
    assert 'id="language"' in cfg_html
    assert '/console/nm-i18n.js' in cfg_html
    assert "nm-i18n.js" in web_mod.WebHandler._CONSOLE_ASSETS
    if shutil.which("node"):
        scripts = re.findall(r"<script>(.*?)</script>", cfg_html, flags=re.S)
        assert scripts
        chk = subprocess.run(["node", "--check"], input=scripts[0], text=True, capture_output=True)
        assert chk.returncode == 0, chk.stderr
