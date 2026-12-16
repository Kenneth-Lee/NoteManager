from __future__ import annotations

import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from notemanager import index_db, index_query
from notemanager.builder import full_build
from notemanager.daemon import NoteManagerDaemon
from notemanager import web


def _root(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    root.mkdir()
    (root / "a.md").write_text("# Alpha\n\n## 章节甲\n\n正文\n", encoding="utf-8")
    (root / "b.md").write_text("# Beta\n\n[链接](a.md)\n", encoding="utf-8")
    full_build(root)
    index_db.rebuild_index(root)
    return root


def _daemon(root: Path):
    d = object.__new__(NoteManagerDaemon)
    d._lock = threading.Lock()
    d._observers = {str(root): str(root)}
    d.config = {}
    return d


def test_daemon_index_search_and_relations(tmp_path):
    root = _root(tmp_path)
    d = _daemon(root)
    search = d.index_search(0, "章节")
    assert search["ok"] is True
    assert search["results"] == index_query.search(root, "章节")
    relations = d.index_relations(0, "a.html")
    assert relations["ok"] is True
    assert relations["doc"]["backlinks"][0]["path"] == "b.html"
    assert d.index_search(99, "x")["ok"] is False


def test_web_index_routes_parse_params(tmp_path):
    calls = {}

    class FakeDaemon:
        def index_search(self, project, query, limit=200, scope=""):
            calls["search"] = (project, query, limit, scope)
            return {"ok": True, "results": [{"type": "fname", "title": query}]}

        def index_relations(self, project, path):
            calls["relations"] = (project, path)
            return {"ok": True, "doc": {"title": path}}

    old = web.WebHandler.daemon_ref
    web.WebHandler.daemon_ref = FakeDaemon()
    server = ThreadingHTTPServer(("127.0.0.1", 0), web.WebHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        with urllib.request.urlopen(
            base + "/api/index/search?project=2&q=%E7%AB%A0%E8%8A%82&limit=17&scope=sub"
        ) as r:
            data = json.loads(r.read().decode("utf-8"))
        assert data["ok"] is True
        assert calls["search"] == ("2", "章节", 17, "sub")
        with urllib.request.urlopen(
            base + "/api/index/relations?project=2&path=a.html"
        ) as r:
            data = json.loads(r.read().decode("utf-8"))
        assert data["doc"]["title"] == "a.html"
        assert calls["relations"] == ("2", "a.html")
    finally:
        server.shutdown()
        server.server_close()
        web.WebHandler.daemon_ref = old
