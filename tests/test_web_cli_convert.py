"""页面命令栏里 `:nmr convert` 的路径缩写：% 或没写路径都指当前笔记，产物默认去下载目录。

页面没有“当前目录”的概念，子进程的 cwd 是本页所在工程目录，所以 % 换成相对工程根的笔记路径。
真浏览器测试：拦截 /api/cli 的请求，看发出去的 argv。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_browser_editor_smoke import _make_project, _run_browser  # noqa: E402

SCRIPT = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  var posts = [];
  var realFetch = window.fetch;
  window.fetch = function (url, opts) {
    url = String(url);
    if (url !== '/api/cli') return realFetch.apply(this, arguments);
    var body = {};
    try { body = JSON.parse(opts && opts.body || '{}'); } catch (e) {}
    posts.push(body.argv || []);
    return Promise.resolve({ok: true, status: 200, json: function () { return Promise.resolve({ok: true, job: 7}); }});
  };
  try {
    var p = window.NM_PROFILE || {};
    out.rel = p.source_rel;
    out.explicitPct = window.__nmCliExpandConvert(['nmr', 'convert', '%', '--to', 'md']);
    out.noPath = window.__nmCliExpandConvert(['nmr', 'convert', '--to', 'rst']);
    out.ownPath = window.__nmCliExpandConvert(['nmr', 'convert', 'other.rst', '--to', 'md']);
    out.withOutput = window.__nmCliExpandConvert(['nmr', 'convert', '%', '--to', 'md', '-o', '/tmp/x.zip']);
    out.dirWithOutput = window.__nmCliExpandConvert(['nmr', 'convert', '--to', 'md', '--dir']);
    out.other = window.__nmCliExpandConvert(['nmr', 'status']);
    window.__nmCliRun('convert % --to md');
    window.__nmCliRun('convert --to rst');
    window.__nmCliRun('convert ../other.rst --to md');
  } catch (e) { out.error = String(e); }
  setTimeout(function () { out.posts = posts; document.title = JSON.stringify(out); }, 400);
}, 300); });
</script>"""


def test_web_cli_convert_expands_percent_to_current_note(tmp_path):
    ui = _make_project(tmp_path, "# 标题\n\n正文\n", ext=".rst")
    r = _run_browser(ui / "a.html", SCRIPT, api_handler=lambda h: None, budget_ms=8000)
    assert not r.get("error"), r
    assert r["rel"] == "a.rst", r
    assert r["explicitPct"] == ["nmr", "convert", "a.rst", "--to", "md", "--downloads"]
    assert r["noPath"] == ["nmr", "convert", "a.rst", "--to", "rst", "--downloads"]
    assert r["ownPath"] == ["nmr", "convert", "other.rst", "--to", "md"]            # 自己写了路径：不动
    assert r["withOutput"] == ["nmr", "convert", "a.rst", "--to", "md", "-o", "/tmp/x.zip"]   # 有 -o：不加 --downloads
    assert r["dirWithOutput"] == ["nmr", "convert", "a.rst", "--to", "md", "--dir", "--downloads"]
    assert r["other"] == ["nmr", "status"]
    assert r["posts"][0] == ["nmr", "convert", "a.rst", "--to", "md", "--downloads"]
    assert r["posts"][2] == ["nmr", "convert", "../other.rst", "--to", "md"]
