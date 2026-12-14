from notemanager.renderer.template import wrap_html
from notemanager.web_client_js import CLIENT_BOOTSTRAP_JS


def test_window_id_in_browser_title_and_copy_badge():
    page = wrap_html("<p>x</p>", "X", "x.html")
    assert 'id="nm-page-id"' in page
    assert "nmSetPageTitle" in CLIENT_BOOTSTRAP_JS
    assert "'nmr: '" in CLIENT_BOOTSTRAP_JS
    assert "NM_CLIENT_ID" in CLIENT_BOOTSTRAP_JS
    assert "页面 ID:" in CLIENT_BOOTSTRAP_JS


def test_search_help_contains_regex_cheatsheet():
    page = wrap_html("<p>x</p>", "X", "x.html")
    assert "正则表达式速查" in page
    assert "&#92;bpi&#92;b" in page
    assert "chapter:^pi$" in page
    assert "ASCII 单词边界" in page


def test_source_path_badge_is_copyable():
    page = wrap_html(
        "<p>x</p>", "X", "a.html",
        source_path="test/a.rst",
        source_abs_path="/home/u/proj/test/a.rst",
    )
    assert 'id="nm-source-file-badge"' in page
    assert 'data-nm-copy="/home/u/proj/test/a.rst"' in page
