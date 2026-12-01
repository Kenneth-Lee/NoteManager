from notemanager.renderer.rst_renderer import render_rst


def test_literal_block_escapes_html_like_text():
    body = render_rst("说明：::\n\n  <AI的答复>\n", "x.rst")["body"]
    assert '<pre class="literal-block">&lt;AI的答复&gt;</pre>' in body
    assert "<AI的答复>" not in body


def test_literal_block_preserves_entities():
    body = render_rst("说明：::\n\n  &lt;已有&gt;\n", "x.rst")["body"]
    assert '<pre class="literal-block">&lt;已有&gt;</pre>' in body
