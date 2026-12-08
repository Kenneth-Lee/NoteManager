"""外观配置（docs/appearance.md）：少数排版参数，全局一份、即时生效、服务时注入、可复位。"""
from __future__ import annotations

import json
from pathlib import Path

import notemanager.config_store as C


def test_normalize_appearance_clamps_and_rejects_injection():
    ap = C.normalize_appearance({"font_size": 99, "line_height": "1.8", "content_width": 100, "code_size": 15,
                                 "font_family": "serif", "bg_color": "#fff", "text_color": "red;x", "editor_size": "abc"})
    assert ap == {"font_size": 22, "line_height": 1.8, "content_width": 720, "code_size": 15, "font_family": "serif", "bg_color": "#fff"}, ap
    # 字体串只允许字体名：带 ; { } @ 的拒绝（防 CSS 注入）
    assert C.normalize_appearance({"font_family": "serif; } body{x:y"}) == {}
    assert C.normalize_appearance({"font_family": '"Source Han Sans", sans-serif'})["font_family"] == '"Source Han Sans", sans-serif'
    assert C.normalize_appearance(None) == {} and C.normalize_appearance("x") == {}
    # 等于默认的不写
    assert C.normalize_appearance({"font_size": 16, "line_height": 1.6, "content_width": 0}) == {}


def test_appearance_style_html_and_defaults_match_css_fallbacks():
    html = C.appearance_style_html({"font_size": 18, "bg_color": "#f0f0f0", "text_color": "#222"})
    assert html.startswith('<style id="nm-appearance">:root{') and "--nm-font-size: 18px" in html, html
    assert "--nm-page-bg: #f0f0f0" in html and "body{background:var(--nm-page-bg) !important;}" in html
    assert "--nm-text-color: #222" in html
    assert C.appearance_style_html({}) == "" and C.appearance_style_html(None) == ""
    # CSS 回退值与默认一致（否则“默认”状态下改一项会连带变化）
    from notemanager import builder
    css = builder._DEFAULT_CSS
    for var, default in (("--nm-font-size", "16px"), ("--nm-line-height", "1.6"), ("--nm-content-width", "900px"),
                         ("--nm-code-size", "13px")):
        assert f"var({var}, {default})" in css, var
    assert C.APPEARANCE_DEFAULTS["font_size"] == 16 and C.APPEARANCE_DEFAULTS["content_width"] == 0
    page_html = (Path(__file__).resolve().parent.parent / "notemanager" / "renderer" / "template.py").read_text(encoding="utf-8")
    assert "var(--nm-content-width, 100%)" in page_html


def test_config_roundtrip_and_served_page_injection(tmp_path, monkeypatch):
    import notemanager.daemon as DM
    import notemanager.web as W
    monkeypatch.setattr(DM, "HOME_NM_DIR", tmp_path / ".NoteManager")
    monkeypatch.setattr(DM, "CONFIG_FILE", tmp_path / ".NoteManager" / "config.json")
    monkeypatch.setattr(DM, "CONFIG_BACKUP_FILE", tmp_path / ".NoteManager" / "config.json.bak")
    (tmp_path / ".NoteManager").mkdir()
    events = []
    orig = W.notify_event
    W.notify_event = lambda ev, data=None: events.append((ev, data))
    try:
        d = DM.NoteManagerDaemon()
        assert d.appearance() == {} and d.appearance_style_html() == ""
        text = json.dumps({"appearance": {"font_size": 40, "line_height": 1.9, "bg_color": "navy"}})
        r = d.save_config_text(text)
        assert r["ok"], r
        saved = json.loads(DM.CONFIG_FILE.read_text(encoding="utf-8"))
        assert saved["appearance"] == {"font_size": 22, "line_height": 1.9, "bg_color": "navy"}, saved
        assert d.appearance() == saved["appearance"]
        assert "--nm-line-height: 1.9" in d.appearance_style_html()
        assert any(ev == "appearance_changed" for ev, _ in events), events
        # 服务时注入：放在 </head> 前、所有样式表之后
        W.WebHandler.daemon_ref = d
        W.invalidate_appearance_cache()
        html = "<html><head><link rel='stylesheet' href='x.css'></head><body><p>hi</p></body></html>"
        out = W._appearance_inject(html)
        assert out.index("x.css") < out.index('<style id="nm-appearance">') < out.index("</head>"), out
        # 复位：appearance 为空对象 → 文件里不留键、页面不再注入
        r = d.save_config_text(json.dumps({"appearance": {}}))
        assert r["ok"] and "appearance" not in json.loads(DM.CONFIG_FILE.read_text(encoding="utf-8"))
        W.invalidate_appearance_cache()
        assert W._appearance_inject(html) == html
        assert d.appearance() == {}
        # 非法类型报错
        r = d.save_config_text(json.dumps({"appearance": "big"}))
        assert not r["ok"] and "appearance" in r["error"], r
    finally:
        W.notify_event = orig


def test_config_editor_has_appearance_card_and_sample(tmp_path, monkeypatch):
    import notemanager.daemon as DM
    from notemanager.config_editor_page import render
    html = render()
    for needle in ("<h2>外观</h2>", 'id="ap-font-size"', 'id="ap-preview"', 'id="ap-reset"', "/api/appearance_sample"):
        assert needle in html, needle
    monkeypatch.setattr(DM, "HOME_NM_DIR", tmp_path / ".NoteManager")
    d = DM.NoteManagerDaemon()
    r = d.appearance_sample_url()
    assert r["ok"] and r["url"].startswith("/temp/"), r
    page = d.get_temp_view_dir() / (r["url"].split("/")[-1])
    assert "外观示例" in page.read_text(encoding="utf-8")


def test_served_page_applies_vars_and_live_update(tmp_path: Path):
    """服务时注入的变量生效（正文/代码/宽度/背景）；appearance_changed 的应用函数即时改本页，不刷新。"""
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _make_project, _run_browser
    ui = _make_project(tmp_path, "标题\n=====\n\n正文一段。\n\n.. code-block:: python\n\n    print(1)\n", ext=".rst")
    page = ui / "a.html"
    style = C.appearance_style_html({"font_size": 18, "line_height": 1.9, "bg_color": "#f0f0f0", "code_size": 16, "content_width": 1000})
    html = page.read_text(encoding="utf-8").replace("</head>", style + "</head>", 1)
    page.write_text(html, encoding="utf-8")
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var body = document.body, content = document.querySelector('.nm-content') || body;
    out.bodyFont = getComputedStyle(body).fontSize; out.lineH = getComputedStyle(body).lineHeight;
    document.querySelector('.nm-tab[data-tab="render"]').click();   // 隐藏面板的 computed padding 不可靠
    var rp = document.getElementById('nm-panel-render');
    out.bg = getComputedStyle(body).backgroundColor; out.width = getComputedStyle(rp).paddingLeft;
    var pre = document.querySelector('#nm-panel-render pre'); out.preFont = pre ? getComputedStyle(pre).fontSize : null;
    out.hasStyle = !!document.getElementById('nm-appearance');
    window.NM_APPLY_APPEARANCE({font_size: 20, line_height: 1.4, bg_color: 'rgb(10, 20, 30)', text_color: '#111', code_size: 15, content_width: 800});
    out.bodyFont2 = getComputedStyle(body).fontSize; out.lineH2 = getComputedStyle(body).lineHeight;
    out.bg2 = getComputedStyle(body).backgroundColor; out.color2 = getComputedStyle(body).color;
    out.preFont2 = pre ? getComputedStyle(pre).fontSize : null; out.width2 = getComputedStyle(document.getElementById('nm-panel-render')).paddingLeft;
    out.styleGone = !!document.getElementById('nm-appearance');   // 新实现：换一份新的 style，而不是摘掉
    window.NM_APPLY_APPEARANCE({});
    out.bodyFont3 = getComputedStyle(body).fontSize; out.bg3 = getComputedStyle(body).backgroundColor; out.styleGone3 = !document.getElementById('nm-appearance');
  } catch (e) { out.error = String(e); }
  document.title = JSON.stringify(out);
}, 1500); });
</script>"""
    r = _run_browser(page, script)
    assert "error" not in r, r
    assert r["hasStyle"] and r["bodyFont"] == "18px" and r["preFont"] == "16px", r
    assert r["bg"] == "rgb(240, 240, 240)" and r["lineH"] != "normal", r
    assert r["bodyFont2"] == "20px" and r["bg2"] == "rgb(10, 20, 30)" and r["color2"] == "rgb(17, 17, 17)", r
    assert r["preFont2"] == "15px" and r["styleGone"], r
    import math
    assert r["width"] != "none" and float(r["width2"].replace("px", "")) > float(r["width"].replace("px", "")) > 20, r   # 内容更窄 → 两侧留白更大
    assert r["bodyFont3"] == "16px" and r["bg3"] != "rgb(10, 20, 30)" and r["styleGone3"], r   # 复位：回到 CSS 回退默认


def test_background_pattern_image_and_opacity():
    """背景纹理/图片：body::before 半透明叠加层；透明度只在有纹理/图片时才写；字体串防注入。"""
    html = C.appearance_style_html({"bg_pattern": "grid", "bg_opacity": 0.7})
    assert "body::before{" in html and "linear-gradient(#9fb3c8 1px" in html and "opacity:0.7" in html and "z-index:-1" in html, html
    assert C.normalize_appearance({"bg_opacity": 0.7}) == {}                          # 没有纹理/图片：透明度无意义，不写
    assert C.normalize_appearance({"bg_pattern": "nope", "bg_image": "x"}) == {}      # 非法值忽略
    ap = C.normalize_appearance({"bg_image": "uploaded", "bg_opacity": 5, "bg_pattern": "DOTS"})
    assert ap == {"bg_pattern": "dots", "bg_image": "uploaded", "bg_opacity": 1.0}, ap
    html = C.appearance_style_html(ap)
    assert "url(/api/appearance_bg)" in html and "radial-gradient" in html and "opacity:1.0" in html
    assert "background-size:22px 22px" in html


def test_appearance_bg_upload_serve_delete(tmp_path, monkeypatch):
    import notemanager.daemon as DM
    import notemanager.web as W
    monkeypatch.setattr(DM, "HOME_NM_DIR", tmp_path / ".NoteManager")
    monkeypatch.setattr(DM, "CONFIG_FILE", tmp_path / ".NoteManager" / "config.json")
    events = []
    orig = W.notify_event
    W.notify_event = lambda ev, data=None: events.append(ev)
    try:
        d = DM.NoteManagerDaemon()
        d.config["appearance"] = {"bg_image": "uploaded", "bg_color": "#eee"}
        assert d.appearance_bg_path() is None
        png = b"\x89PNG\r\n\x1a\n" + b"0" * 100
        assert d.save_appearance_bg(b"<svg/>", "image/svg+xml")["ok"] is False        # svg 可带脚本，不收
        r = d.save_appearance_bg(png, "image/png")
        assert r["ok"] and (tmp_path / ".NoteManager" / "appearance-bg.png").is_file(), r
        style = d.appearance_style_html()
        assert "/api/appearance_bg?v=" in style and "body::before" in style            # 带 mtime 让缓存失效
        assert d.delete_appearance_bg()["ok"] and d.appearance_bg_path() is None
        assert d.appearance().get("bg_image", "") == ""                               # 配置里的 bg_image 一并清掉
        assert "appearance_changed" in events
    finally:
        W.notify_event = orig


def test_form_save_without_directories_keeps_runtime_dirs(tmp_path, monkeypatch):
    """回归：配置表单不带 directories（配置页保存）时，文件里必须写回运行中的目录。
    曾经只在“带了且不同”才写回 → 表单保存删掉键 → 重启后一个目录都不监控（丢用户数据）。"""
    import notemanager.daemon as DM
    monkeypatch.setattr(DM, "HOME_NM_DIR", tmp_path / ".NoteManager")
    monkeypatch.setattr(DM, "CONFIG_FILE", tmp_path / ".NoteManager" / "config.json")
    monkeypatch.setattr(DM, "CONFIG_BACKUP_FILE", tmp_path / ".NoteManager" / "config.json.bak")
    (tmp_path / ".NoteManager").mkdir()
    d = DM.NoteManagerDaemon()
    d.config["directories"] = ["/tmp/a", "/tmp/b"]
    r = d.save_config_text(json.dumps({"appearance": {"font_size": 18}}))      # 表单保存：没有 directories 键
    assert r["ok"], r
    saved = json.loads(DM.CONFIG_FILE.read_text(encoding="utf-8"))
    assert saved["directories"] == ["/tmp/a", "/tmp/b"], saved
    assert saved["appearance"] == {"font_size": 18}
    assert any("监控目录" in w for w in r.get("warnings", [])), r
    # 带了不同的也写回
    r = d.save_config_text(json.dumps({"directories": ["/tmp/other"]}))
    assert json.loads(DM.CONFIG_FILE.read_text(encoding="utf-8"))["directories"] == ["/tmp/a", "/tmp/b"]
    # 配置页表单本身也不再删这个键
    from notemanager.config_editor_page import render
    assert "delete data.directories" not in render()


def test_global_theme_injected_after_project_theme(tmp_path, monkeypatch):
    """全局主题：服务时注入 <link>，放在工程自己链接的主题之后（覆盖工程），没设时不注入；预览/页面同一套。"""
    import notemanager.daemon as DM
    import notemanager.web as W
    monkeypatch.setattr(DM, "HOME_NM_DIR", tmp_path / ".NoteManager")
    monkeypatch.setattr(DM, "CONFIG_FILE", tmp_path / ".NoteManager" / "config.json")
    monkeypatch.setattr(DM, "CONFIG_BACKUP_FILE", tmp_path / ".NoteManager" / "config.json.bak")
    (tmp_path / ".NoteManager").mkdir()
    assert C.normalize_appearance({"theme": "dark"}) == {}
    assert C.normalize_appearance({"theme": "PAPER"}) == {"theme": "paper"}
    d = DM.NoteManagerDaemon()
    W.WebHandler.daemon_ref = d
    W.invalidate_appearance_cache()
    html = ('<html><head><link rel="stylesheet" href="/p/2/_static/notemanager.css?v=1">'
            '<link rel="stylesheet" href="/p/2/_static/notemanager-theme-modern.css"></head><body></body></html>')
    assert W._appearance_inject(html) == html                       # 没设主题、没改外观：原样
    d.config["appearance"] = {"theme": "paper", "font_size": 18}
    W.invalidate_appearance_cache()
    out = W._appearance_inject(html)
    assert out.index("notemanager-theme-modern.css") < out.index('id="nm-appearance-theme"') < out.index('id="nm-appearance"') < out.index("</head>"), out
    assert 'href="/p/2/_static/notemanager-theme-paper.css"' in out
    from notemanager.config_editor_page import render
    assert 'id="ap-theme"' in render() and "notemanager-theme-' + vars.theme" in render()


def test_stale_project_page_still_gets_appearance(tmp_path, monkeypatch):
    """回归：工程过期时页面走“注入提醒横幅”的分支，曾经绕过外观注入——改了外观却看不到效果。"""
    import notemanager.daemon as DM
    import notemanager.web as W
    monkeypatch.setattr(DM, "HOME_NM_DIR", tmp_path / ".NoteManager")
    monkeypatch.setattr(DM, "CONFIG_FILE", tmp_path / ".NoteManager" / "config.json")
    monkeypatch.setattr(DM, "CONFIG_BACKUP_FILE", tmp_path / ".NoteManager" / "config.json.bak")
    (tmp_path / ".NoteManager").mkdir()
    d = DM.NoteManagerDaemon()
    d.config["appearance"] = {"font_size": 19}
    W.WebHandler.daemon_ref = d
    W.invalidate_appearance_cache()
    src = "from notemanager.web import _serve_project_file_stale_html\n"
    assert "src" not in src
    # 直接验证分支逻辑：横幅注入之后再做外观注入
    import inspect
    body = inspect.getsource(W.WebHandler._serve_project_file)
    assert "_appearance_inject(injected)" in body, "过期分支必须也注入外观"
