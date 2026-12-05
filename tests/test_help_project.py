from pathlib import Path

import notemanager.help as help_mod


def test_builtin_help_project_builds_read_only_pages(tmp_path, monkeypatch):
    monkeypatch.setattr(help_mod, "HOME_NM_DIR", tmp_path)
    monkeypatch.setattr(help_mod, "_BUILT", None)
    html_dir = help_mod.ensure_help_html()
    assert (html_dir / "index.html").is_file()
    assert (html_dir / "editor.html").is_file()
    assert (html_dir / "objects.html").is_file()
    assert (html_dir / "workspace.html").is_file()
    index = (html_dir / "index.html").read_text(encoding="utf-8")
    assert "NoteManager WebUI" in index   # 首页标题（home.rst）
    assert '"editable": false' in index
    assert "nm-help.js" in index
    assert 'href="editor.html"' in index
    assert "nm-source-statusbar" in index
    assert (html_dir / "_static" / "nm-help.js").is_file()


def test_help_route_serves_builtin_index(tmp_path, monkeypatch):
    import urllib.request

    monkeypatch.setattr(help_mod, "HOME_NM_DIR", tmp_path)
    monkeypatch.setattr(help_mod, "_BUILT", None)
    html_dir = help_mod.ensure_help_html()

    class FakeDaemon:
        def get_help_html_dir(self):
            return html_dir

    from notemanager.web import start_web_server
    server = start_web_server(FakeDaemon(), 0)
    try:
        port = server.server_address[1]
        body = urllib.request.urlopen(
            f"http://127.0.0.1:{port}/help/", timeout=5
        ).read().decode("utf-8")
        assert "NoteManager WebUI" in body
    finally:
        server.shutdown()
        server.server_close()
