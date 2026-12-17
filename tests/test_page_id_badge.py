from notemanager.renderer.template import wrap_html
from notemanager.web_client_js import CLIENT_BOOTSTRAP_JS


def test_window_id_in_browser_title_and_copy_badge():
    page = wrap_html("<p>x</p>", "X", "x.html")
    assert 'id="nm-page-id"' in page
    assert "nmSetPageTitle" in CLIENT_BOOTSTRAP_JS
    assert "'nmr: '" in CLIENT_BOOTSTRAP_JS
    assert "NM_CLIENT_ID" in CLIENT_BOOTSTRAP_JS
    assert "页面 ID:" in CLIENT_BOOTSTRAP_JS


def test_search_help_lives_in_help_and_has_category_button():
    page = wrap_html("<p>x</p>", "X", "x.html")
    assert 'id="nm-search-cat-btn"' in page
    assert 'data-search-prefix="fn:"' in page
    assert 'nmHelpSearchDoc(event)' in page
    # The long syntax/regex cheatsheet lives in the built-in help, not another
    # copy inside every page.
    assert "正则表达式速查" not in page


def test_source_path_badge_is_copyable():
    page = wrap_html(
        "<p>x</p>", "X", "a.html",
        source_path="test/a.rst",
        source_abs_path="/home/u/proj/test/a.rst",
    )
    assert 'id="nm-source-file-badge"' in page
    assert 'data-nm-copy="/home/u/proj/test/a.rst"' in page
