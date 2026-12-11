"""页面的“转成其它格式”对话框：后端 daemon.convert_note_zip + /api/convert_note 路由，
前端对话框的请求体/下载/报告（真浏览器）。"""

from __future__ import annotations

import http.client
import io
import json
import urllib.parse
import zipfile
from pathlib import Path

import pytest

from notemanager.builder import full_build
from notemanager.daemon import NoteManagerDaemon
from notemanager.web import start_web_server


def _project(tmp_path: Path, files: dict[str, str]) -> Path:
    root = tmp_path / "project"
    root.mkdir()
    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    return root


def _daemon_with(root: Path, monkeypatch) -> NoteManagerDaemon:
    import notemanager.daemon as DM
    monkeypatch.setattr(DM, "HOME_NM_DIR", root.parent / ".NoteManager")
    d = NoteManagerDaemon()
    d._observers = {str(root): object()}
    return d


def test_daemon_convert_note_zip(tmp_path, monkeypatch):
    root = _project(tmp_path, {
        "a.rst": "标题\n====\n\n:dtag:`x`\n\n正文 :ref:`b`\n",
        "b.rst": "B 的标题\n========\n\n内容\n",
        "_static/p.png": "PNG",
        "c.md": "# C\n\n看图 ![](_static/p.png)\n",
    })
    d = _daemon_with(root, monkeypatch)
    blob, name, report = d.convert_note_zip(0, "a.rst", "md")
    assert name == "a.md.zip"
    with zipfile.ZipFile(io.BytesIO(blob)) as zf:
        assert "a.md" in zf.namelist()
        text = zf.read("a.md").decode("utf-8")
    assert text.startswith("# 标题") and "《B 的标题》" in text
    assert "标签" in report and "改成文字" in report

    blob, name, _ = d.convert_note_zip(0, "c.md", "rst", links="inline", keep_docinfo=True)
    assert name == "c.rst.zip"
    with zipfile.ZipFile(io.BytesIO(blob)) as zf:
        assert sorted(zf.namelist()) == ["c.rst", "c_files/p.png"]

    # 路径和参数校验
    with pytest.raises(FileNotFoundError):
        d.convert_note_zip(0, "nope.rst", "md")
    with pytest.raises(ValueError):
        d.convert_note_zip(0, "../outside.rst", "md")
    with pytest.raises(ValueError):
        d.convert_note_zip(0, "a.txt", "md")
    assert d.convert_note_zip(9, "a.rst", "md")[2] == "无效工程编号"
    with pytest.raises(ValueError):
        d.convert_note_zip(0, "a.rst", "rst")      # 已经是 rst：没有可转的格式


def test_convert_api_route_downloads_zip_with_report(tmp_path, monkeypatch):
    root = _project(tmp_path, {"a.rst": "标题\n====\n\n:dtag:`x`\n\n正文\n"})
    d = _daemon_with(root, monkeypatch)
    server = start_web_server(d, 0)
    port = server.server_address[1]
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        body = json.dumps({"project": 0, "source_rel": "a.rst", "to": "md"})
        conn.request("POST", "/api/convert_note", body=body, headers={"Content-Type": "application/json"})
        resp = conn.getresponse()
        data = resp.read()
        assert resp.status == 200
        assert resp.getheader("Content-Type") == "application/zip"
        assert resp.getheader("Content-Disposition") == 'attachment; filename="a.md.zip"'
        report = urllib.parse.unquote(resp.getheader("X-NM-Convert-Report") or "")
        assert "标签" in report
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            assert zf.namelist() == ["a.md"]

        # 中文笔记名：ASCII 兜底 + X-NM-Filename 带原名
        (root / "中文笔记.rst").write_text("中文标题\n========\n\n正文\n", encoding="utf-8")
        conn.request("POST", "/api/convert_note",
                     body=json.dumps({"project": 0, "source_rel": "中文笔记.rst", "to": "md"}),
                     headers={"Content-Type": "application/json"})
        r2 = conn.getresponse()
        r2.read()
        assert r2.status == 200
        assert urllib.parse.unquote(r2.getheader("X-NM-Filename") or "") == "中文笔记.md.zip"
        assert r2.getheader("Content-Disposition").startswith('attachment; filename="')

        # 错误分支是 JSON
        conn.request("POST", "/api/convert_note",
                     body=json.dumps({"project": 0, "source_rel": "nope.rst", "to": "md"}),
                     headers={"Content-Type": "application/json"})
        r3 = conn.getresponse()
        payload = json.loads(r3.read())
        assert not payload["ok"] and "不存在" in payload["error"]

        conn.request("POST", "/api/convert_note",
                     body=json.dumps({"project": 0, "source_rel": "a.rst", "to": "pdf"}),
                     headers={"Content-Type": "application/json"})
        r4 = conn.getresponse()
        assert not json.loads(r4.read())["ok"]
    finally:
        server.shutdown()
        server.server_close()


BROWSER_SCRIPT = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {requests: [], downloads: []};
  var realFetch = window.fetch;
  var report = '已删除的内部设施：标签 1 处\\n图片：\\n  _static/p.png → a_files/p.png';
  window.fetch = function (url, opts) {
    url = String(url);
    if (url.indexOf('/api/convert_note') !== 0) return realFetch.apply(this, arguments);
    var body = {};
    try { body = JSON.parse(opts && opts.body || '{}'); } catch (e) {}
    out.requests.push([url, body]);
    var zip = new Blob([new Uint8Array([80, 75, 5, 6])], {type: 'application/zip'});
    return Promise.resolve({
      ok: true, status: 200,
      headers: {get: function (k) {
        k = String(k).toLowerCase();
        if (k === 'content-type') return 'application/zip';
        if (k === 'content-disposition') return 'attachment; filename="a.md.zip"';
        if (k === 'x-nm-convert-report') return encodeURIComponent(report);
        if (k === 'x-nm-filename') return '';
        return '';
      }},
      blob: function () { return Promise.resolve(zip); }
    });
  };
  var origCreate = URL.createObjectURL;
  URL.createObjectURL = function (blob) { out.downloads.push('blob'); return 'blob:fake'; };
  URL.revokeObjectURL = function () {};
  var realClick = HTMLAnchorElement.prototype.click;
  HTMLAnchorElement.prototype.click = function () { out.downloads.push(this.download); };
  function step(fn) { return new Promise(function (res) { setTimeout(function () { fn(); res(); }, 120); }); }
  (async function () {
    try {
      out.button = !!(document.getElementById('nm-source-convert'));
      document.querySelector('.nm-tab[data-tab="source"]').click();
      await step(function () {});
      document.getElementById('nm-source-convert').click();
      await step(function () { out.open = !!document.querySelector('.nm-convert-overlay.open'); });
      await step(function () { document.querySelector('.nm-convert-run').click(); });
      await step(function () {});
      await step(function () { out.status = (document.querySelector('.nm-convert-status') || {}).textContent || ''; });
      out.report = (document.querySelector('.nm-convert-report') || {}).textContent || '';
      out.reportShown = !(document.querySelector('.nm-convert-report') || {}).hidden;
      out.close = document.querySelector('.nm-convert-close').click();
    } catch (e) { out.error = String(e); }
    document.title = JSON.stringify(out);
  })();
}, 300); });
</script>"""


def test_convert_dialog_in_browser(tmp_path):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _run_browser

    root = _project(tmp_path, {"a.rst": "标题\n====\n\n正文\n", "_static/p.png": "PNG"})
    full_build(root)
    ui = root / ".NoteManager" / "html"
    r = _run_browser(ui / "a.html", BROWSER_SCRIPT, api_handler=lambda h: None, budget_ms=9000)
    assert not r.get("error"), r
    assert r["button"] is True, r
    assert r["open"] is True, r
    assert r["requests"][0][1] == {"project": 0, "source_rel": "a.rst", "to": "md",
                                   "links": "foot", "keep_docinfo": False,
                                   "static_images": "auto"}, r
    assert "a.md.zip" in r["downloads"], r
    assert "已下载 a.md.zip" in r["status"], r
    assert r["reportShown"] and "标签 1 处" in r["report"], r


def test_daemon_convert_note_zip_static_images(tmp_path, monkeypatch):
    """动态图/标注图按 static_images 输出：off 保留 mermaid 代码块。"""
    root = _project(tmp_path, {"a.rst": "标题\n====\n\n.. mermaid::\n\n   flowchart LR\n     A-->B\n"})
    d = _daemon_with(root, monkeypatch)
    blob, _name, report = d.convert_note_zip(0, "a.rst", "md", static_images="off")
    with zipfile.ZipFile(io.BytesIO(blob)) as zf:
        text = zf.read("a.md").decode("utf-8")
    assert "```mermaid" in text and "flowchart LR" in text
    blob, _name, report = d.convert_note_zip(0, "a.rst", "md")
    with zipfile.ZipFile(io.BytesIO(blob)) as zf:
        names = zf.namelist()
        text = zf.read("a.md").decode("utf-8")
    if "mermaid" in " ".join(names):
        assert "mermaid-1.svg" in " ".join(names)
        assert "![mermaid 图 1]" in text
    else:
        # 没有渲染器的机器：保留代码块并说明原因
        assert "```mermaid" in text
        assert "没有转成图片" in report
