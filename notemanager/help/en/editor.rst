Editor
******

The **Source** tab on project pages, the source pane in split view, read-only
help pages, and editable temporary pages all share the same CodeMirror editor.
Two input modes are available via the **Vim** checkbox on the source toolbar
(stored per browser in ``localStorage``, off by default).

.. list-table::
   :header-rows: 1

   * - Mode
     - Best For
     - Input Style
   * - Normal mode
     - Default; standard desktop/web editor users
     - Default CodeMirror keymap; toolbar Save button; ``Ctrl/⌘+Alt+G`` format
   * - Vim mode
     - Vim users
     - CodeMirror Vim keymap; ``:`` opens Vim ex command bar for save, write, and object commands

Shared Features in Both Modes
=============================

- **Toolbar**: project pages expose Save, New Note, Paste Image, Import Asset,
  Insert Template Image, Delete, Rename, Convert Format, External Editor, and
  Split View according to page capabilities; temporary pages show Save, Command
  Line, Vim toggle, and general editing actions.
- **Status bar**: line/column ruler and word/character count (read-only pages
  also display an ``ro`` indicator).
- **Editor Settings** (``Ctrl/⌘+Alt+,``): ``tw`` wrap width, ``sw`` indent
  width, ``ai`` auto-indent, color scheme, and text abbreviations.
- **reST underline alignment**: press ``Ctrl-J`` on or below a reST section
  title to expand/adjust its adornment underline to the display width.
- **Formatting**: ``Ctrl/⌘+Alt+G`` formats the current block or selection;
  ``Ctrl/⌘+Alt+Shift+G`` forces the side-by-side formatting preview dialog open.
- **Hard auto-wrap**: typing past ``tw`` automatically wraps prose paragraphs,
  list items, blockquotes, and line blocks without reflowing code blocks,
  tables, or literal blocks.
- **Clipboard image paste**: pasting an image uploads it into ``_static/`` next
  to the current note and inserts the Markdown/reST reference; save the source
  buffer afterwards so the rendered view updates.

.. _editor-normal:

Normal Mode
===========

When **Vim** is unchecked, standard CodeMirror editing keys apply:

- Click **Save** on the toolbar to write to disk; leaving the Source tab with
  unsaved edits prompts to **Save and leave**, **Discard changes**, or
  **Cancel**.
- ``Ctrl/⌘+Alt+G`` / ``Ctrl/⌘+Alt+Shift+G``: format text; ``Ctrl/⌘+Alt+,``:
  editor settings.
- Click **Edit / Insert Object** on the toolbar for tables, math, Mermaid, and
  images; see :doc:`Object Editing <objects>`.
- Pressing ``:`` inside the editor inserts a literal colon; use the toolbar
  command-line button to run unified page/editor commands (``:q``, ``:split``,
  ``:help``, ``:nmr``, ``:table``, etc.).
- Help pages are read-only; temporary pages save directly back to their original
  file and can be revisited from **All temp pages** (``/temp/``).

.. _editor-vim:

Vim Mode
========

Checking **Vim** enables CodeMirror's Vim mode. Standard motions, operators, and
visual selections follow Vim conventions; NoteManager adds the following
extensions and ex commands.

Saving and Exiting
------------------

- ``:w`` / ``:write``: save to disk and stay in the Source tab; ``:w <file>``
  writes the buffer to ``<file>`` while leaving the current note untouched.
- ``:wq`` / ``:x``: save and return to Rendered view (or close split view);
  ``:x`` writes only when modified.
- ``:q`` / ``:quit``: return to Rendered view (prompts if dirty); ``:q!``
  discards unsaved edits.
- ``:wq <file>`` / ``:x <file>``: write to ``<file>`` and leave Source view.
- File paths in ``:w <file>`` are resolved by ``nmrd``: ``~`` expands to home,
  both ``/`` and ``\`` are accepted, and relative paths resolve against the
  project root. Existing files require ``!`` (``E13``); missing parent
  directories are not created implicitly (``E212``). Writing to another file
  leaves the buffer marked dirty if it differs from the current note so changes
  are not lost on rebuild.
- Shell filtering ``:w !<cmd>`` is intentionally unsupported and reports a clear
  message rather than writing a file named ``!<cmd>``.

Object and Page Commands
------------------------

.. list-table::
   :header-rows: 1

   * - Command
     - Action
   * - ``:new``
     - Create a new note
   * - ``:paste`` / ``:img``
     - Paste image from clipboard
   * - ``:import``
     - Import local file or URL asset
   * - ``:ref``
     - Insert reference to existing project asset
   * - ``:object [kind]`` / ``:editobject [kind]``
     - Without argument: edit object under cursor or open picker; with kind: create ``tab``/``math``/``mermaid``/``png``/``jpg``/``svg``/``drawio``
   * - ``:table`` / ``:math`` / ``:formula`` / ``:mermaid``
     - Edit or insert the corresponding object
   * - ``:delete``
     - Move current note to project recycle bin
   * - ``:rename`` / ``:mv``
     - Rename current note
   * - ``:external`` / ``:ext``
     - Open current source file in external editor
   * - ``:split`` / ``:sync``
     - Toggle split view / synchronized scrolling
   * - ``:help`` / ``:h`` / ``:vimhelp``
     - Open built-in help (optional topic)
   * - ``:sidebar`` / ``:sb``
     - Toggle sidebar (``on`` / ``off``)

Editor Settings via ``:set``
----------------------------

- ``:set tw=80`` / ``:set tw?``: text wrap width
- ``:set sw=2``: shift/indent width
- ``:set ai`` / ``:set noai``: smart auto-indent
- ``:colorscheme morning|afternoon|evening``: editor theme
- ``:ab lhs rhs`` / ``:una`` / ``:unabbreviate``: text abbreviations (use
  ``<CR>`` for newline; bare ``:una`` clears all abbreviations)

The Vim command bar supports ``Tab`` completion (including ``:help <topic>``
suggestions). Unexpected trailing characters after ``:w`` / ``:wq`` / ``:x``
report ``E488: Trailing characters`` rather than being ignored silently.

.. _editor-readonly:

Read-Only and Temporary Pages
-----------------------------

Help pages (read-only), temporary rendered pages (writable), and project pages
mount the same CodeMirror view. On read-only help pages
(``capabilities.editable = false``), Vim motions, search, ``:help``, ``:q``, and
``:split`` / ``:sync`` work normally, while write commands report that the
current page is read-only instead of "unknown command".

Page-Level Command Line
=======================

On Rendered views, project home pages, and Normal-mode Source views (via the
toolbar command button), ``:`` opens the page-level command bar. All commands
come from the unified command registry; see
:doc:`Hotkeys and Commands <hotkey_cmd>`.

Editor Settings Dialog
======================

Press ``Ctrl/⌘+Alt+,`` to configure ``tw`` (wrap width), ``sw`` (indent width),
``ai`` (auto-indent), color scheme (``morning``, ``afternoon``, ``evening``),
and abbreviations via form controls.

.. _editor-format:

Formatting
==========

``gq``
------

``gq`` (and ``Ctrl/⌘+Alt+G``) formats:

- Plain paragraphs
- Bullet/numbered lists, nested lists, and multi-paragraph list items
- Markdown blockquotes and reST line blocks
- Explicitly selected literal blocks
- Markdown pipe tables and simple reST grid tables

When multiple formatting interpretations produce different results, a
side-by-side preview dialog lets you pick with number keys, apply with
``Enter``, or cancel with ``Esc`` (``Ctrl/⌘+Alt+Shift+G`` always opens the
chooser).

Vim ``J`` and Folding
=====================

- ``J`` joins CJK lines without inserting unwanted spaces between Chinese
  characters.
- ``zf{motion}`` creates a manual fold; ``{{{1`` / ``}}}`` marker folds and
  Markdown/reST section folds are supported.
- ``zc`` closes the section fold on a heading line (or marker fold on a marker
  line); ``zo`` / ``za`` open or toggle; ``zM`` folds all top-level sections and
  markers; ``zR`` opens all folds.

Folds stay closed when cursor motion passes over them until explicitly opened.
