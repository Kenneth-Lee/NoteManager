from __future__ import annotations

import json
from pathlib import Path


def test_directory_star_is_stored_and_shown_on_home(tmp_path):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _run_browser
    from notemanager.builder import full_build

    root = tmp_path / "project"
    root.mkdir()
    (root / "a.md").write_text("# Root\n\nbody\n", encoding="utf-8")
    (root / "sub").mkdir()
    (root / "sub" / "b.md").write_text("# Sub\n\nbody\n", encoding="utf-8")
    full_build(root)
    page = root / ".NoteManager" / "html" / "index.html"

    result = _run_browser(
        page,
        """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var btn = document.querySelector('#nm-reading-controls button');
    out.label = btn ? btn.textContent : null;
    if (btn) btn.click();
    var key = 'nm-reading:' + document.body.getAttribute('data-nm-project');
    out.state = JSON.parse(localStorage.getItem(key) || '{}');
    // Force the same refresh path used when returning to a cached homepage.
    window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted: true}));
    setTimeout(function () {
      var home = document.getElementById('nm-reading-home');
      out.homeText = home ? home.textContent : '';
      document.title = JSON.stringify(out);
    }, 800);
  } catch (e) { document.title = JSON.stringify({error: String(e)}); }
}, 800); });
</script>""",
        suffix="#nm-dir=sub",
        budget_ms=7000,
    )
    assert result.get("error") is None, result
    assert result["label"] and "星标" in result["label"], result
    assert "dir:sub" in result["state"].get("star", {}), result
    assert "sub" in result.get("homeText", ""), result
