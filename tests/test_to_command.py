from __future__ import annotations

import http.client
import json
from pathlib import Path

from notemanager.daemon import NoteManagerDaemon
from notemanager.web import start_web_server


def _daemon(tmp_path: Path) -> NoteManagerDaemon:
    root = tmp_path / "project"
    (root / "dir" / "sub").mkdir(parents=True)
    (root / "dir" / "note.rst").write_text("Note\n====\n", encoding="utf-8")
    d = NoteManagerDaemon()
    d._observers = {str(root): None}
    d.config["directories"] = [str(root)]
    d.config["default_project"] = str(root)
    return d


def test_to_resolves_default_project_name_id_directory_and_note(tmp_path):
    d = _daemon(tmp_path)
    root = Path(next(iter(d._observers)))
    assert d.resolve_to("")["url"] == "/p/0/"
    assert d.resolve_to("$$")["url"] == "/"
    assert d.resolve_to("dir")["url"] == "/p/0/#nm-dir=dir"
    assert d.resolve_to("dir/sub")["url"] == "/p/0/#nm-dir=dir%2Fsub"
    assert d.resolve_to("dir/note")["url"] == "/p/0/dir/note.html"
    assert d.resolve_to("$" + root.name + "/dir/note.rst")["url"] == "/p/0/dir/note.html"
    assert d.resolve_to("$#0/dir/note")["url"] == "/p/0/dir/note.html"
    assert d.resolve_to("$#99")["ok"] is False
    assert d.resolve_to("missing")["ok"] is False
    assert d.resolve_to("$" + root.name + "/../outside")["ok"] is False


def test_to_api_returns_url(tmp_path):
    d = _daemon(tmp_path)
    server = start_web_server(d, 0)
    port = server.server_address[1]
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        body = json.dumps({"target": "dir/note"}).encode("utf-8")
        conn.request("POST", "/api/to", body, {
            "Content-Type": "application/json",
            "Content-Length": str(len(body)),
        })
        r = conn.getresponse()
        data = json.loads(r.read())
        assert r.status == 200 and data["ok"] is True, data
        assert data["url"] == "/p/0/dir/note.html"
    finally:
        conn.close()
        server.shutdown()
        server.server_close()
