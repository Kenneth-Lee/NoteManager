Settings, Templates, and Assets
===============================

- **Settings**: click **Config File** in the top-right corner of the Console
  (URL ``/config``, or run ``:config`` from any colon command bar). A persistent
  bottom save bar lets you edit UI language, default project, max windows,
  command aliases, network settings, external editors, and appearance stored in
  ``~/.NoteManager/config.json``. Except for port and transport changes (which
  require ``nmr start --restart``), live settings take effect immediately upon
  saving or running ``nmr reload``. Note that **Editor Settings**
  (``Ctrl/⌘+Alt+,`` in the Source tab) is separate and configures per-browser
  CodeMirror options (``tw``, ``sw``, color scheme, abbreviations).
- **UI Language**: the first selector in ``/config`` (**UI Language** /
  ``language``, accepting ``"auto"``, ``"zh"``, or ``"en"``; default ``"auto"``
  follows your OS locale and falls back to English when unknown) updates CLI
  outputs, all currently open WebUI tabs, and the built-in ``/help/`` manual
  immediately without rebuilding any project. For a single CLI command, pass
  ``--lang zh|en`` or set ``NMR_LANG=zh|en``. UI language is strictly orthogonal
  to note content—Chinese, English, and mixed-language notes render, wrap,
  detect encodings, and index identically under either UI language.
- **Max Windows**: ``max_windows`` under **General & Windows** (default ``6``,
  ``0`` for unlimited; takes effect immediately). Once reached, unnamed
  ``--new`` or fallback window opens reuse the oldest clean auto-named note or
  temp window, never touching fixed pages (Console, project home, Help) or
  custom-named windows (``--new <name>``).
- **Command Aliases**: the **Command Aliases** card (``alias`` in
  ``config.json``, compatible with ``aliases``) defines Git-style shorthands
  that take effect immediately on save—for example, mapping ``tv`` to
  ``view --new tmp`` lets you run ``nmr tv mynote.md`` in the terminal or
  ``:nmr tv %`` in the browser; see :ref:`Command Aliases <cmd-alias>`.
- **Appearance**: adjust font size, line height, installed local fonts, column
  width, background color/texture/image, and text colors with a live preview on
  the right; saving updates all open pages live without rebuilding. Click
  **Reset Defaults** to restore built-in styling.
- **Render Theme**: choose between **Modern** and **Paper** themes globally in
  **Appearance**, or per project via ``render_theme`` (``modern`` / ``paper``)
  in ``.nmrui.json``. Editor color schemes are switched separately via
  ``:colorscheme``.
- **Note Templates**: clicking **+ New** initializes new notes from
  ``<project>/.NoteManager/template.md|rst|txt`` or
  ``~/.NoteManager/template.md|rst|txt`` if present.
- **Images & Recycle Bin**: **Paste Image** saves clipboard images into
  directory-level ``_static/`` and inserts the link; **Import Asset** copies
  local files or URLs; rendered images support non-destructive SVG annotations;
  and the sidebar **Assets** / **Trash** buttons clean up unreferenced images
  and restore deleted notes or asset batches.
- **Offline Export vs. Format Conversion**: **Export ZIP** on a project home
  page (or ``nmr export``) builds a standalone read-only ``.html.zip`` bundle
  with embedded search for mobile or offline ``file://`` viewing. By contrast,
  ``nmr convert`` (or ``:convert``) converts a **single note** between Markdown
  and reST, packaging its images (and optionally rasterizing Mermaid, draw.io,
  and annotated images).
- **External Editor**: press ``Ctrl/⌘+Alt+E`` to open the current note in your
  configured desktop editor; saving triggers an automatic incremental rebuild.
