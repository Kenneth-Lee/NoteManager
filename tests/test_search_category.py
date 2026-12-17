from __future__ import annotations

from pathlib import Path


def test_search_category_button_adds_replaces_and_clears_prefix(tmp_path):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _make_project, _run_browser

    ui = _make_project(tmp_path, "# Search\n\nbody\n")
    page = ui / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var input = document.getElementById('nm-search');
    var cat = document.getElementById('nm-search-cat-btn');
    input.value = 'alpha';
    cat.click();
    out.menu = document.getElementById('nm-search-categories').classList.contains('show');
    document.querySelector('[data-search-prefix="chapter:"]').click();
    out.chapter = input.value;
    cat.click();
    document.querySelector('[data-search-prefix="fn:"]').click();
    out.fn = input.value;
    cat.click();
    document.querySelector('[data-search-prefix=""]').click();
    out.plain = input.value;
    out.menuClosed = !document.getElementById('nm-search-categories').classList.contains('show');
    out.helpButton = !!document.querySelector('.nm-search-help');
    out.oldPopup = !!document.getElementById('nm-search-help');
    document.title = JSON.stringify(out);
  } catch (e) { document.title = JSON.stringify({error: String(e)}); }
}, 800); });
</script>"""
    r = _run_browser(page, script, budget_ms=6000)
    assert r.get("error") is None, r
    assert r["menu"] is True, r
    assert r["chapter"] == "chapter:alpha", r
    assert r["fn"] == "fn:alpha", r
    assert r["plain"] == "alpha", r
    assert r["menuClosed"] is True, r
    assert r["helpButton"] is True and r["oldPopup"] is False, r
