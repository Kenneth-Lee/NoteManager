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
    out.styleGone = !document.getElementById('nm-appearance');
    window.NM_APPLY_APPEARANCE({});
    out.bodyFont3 = getComputedStyle(body).fontSize; out.bg3 = getComputedStyle(body).backgroundColor;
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
    assert r["bodyFont3"] == "16px" and r["bg3"] != "rgb(10, 20, 30)", r   # 复位：回到 CSS 回退默认
