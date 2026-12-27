Workspace and Reading
*********************

Each project page consists of a sidebar and a main info pane. This page walks
through search, directory navigation, reading, split view, and offline export;
for the complete keybinding and command reference see
:doc:`Hotkeys and Commands <hotkey_cmd>`.

.. _search-syntax:

Search and Indexes
==================

Press ``Ctrl/⌘ K`` to open the Command Palette, or use the sidebar search box
(click **Category** to pick a prefix or ``?`` for quick syntax help). Search
prefixes select which index category to query:

.. list-table::
   :header-rows: 1

   * - Prefix
     - Searches
   * - ``chapter:``
     - Section headings
   * - ``label:``
     - reST ``.. _name:`` anchor labels
   * - ``index:``
     - reST ``.. index::`` / ``:index:`term``` index terms
   * - ``dtag:``
     - Document tags (reST ``:dtag:`tag```, Markdown YAML ``tags:``, inline ``#hashtags``)
   * - ``fn:``
     - Note filenames and directory names (directory hits open the directory home page; ``fname:`` is a legacy alias)
   * - ``grep:``
     - Rendered block-level body text (paragraphs, code blocks, list items)
   * - ``dgrep:``
     - Same as ``grep:``, scoped to the current directory subtree

Queries **without** a prefix search structured metadata
(``chapter`` / ``label`` / ``index`` / ``dtag`` / ``fn``) and **exclude**
``grep:``; write ``grep:`` explicitly for full-text body search.

``grep:`` searches block text extracted from rendered pages. When you need exact
source-line links inside a note, write ``grep:pattern`` as a link target in your
note source so build-time resolution generates a ``#L<line>`` link (see
:doc:`Indexes <ref>`).

Query rules:

- All patterns are evaluated as case-insensitive regular expressions:
  ``chapter:^pi$`` matches an exact title, ``chapter:\bpi\b`` matches a whole
  ASCII word, and CJK substrings match directly.
- Each search executes a single regex query (space-separated words are part of
  one pattern rather than implicit boolean AND); combine terms with regex
  alternation/wildcards as needed.
- ``grep:`` queries run asynchronously; typing new characters supersedes older
  in-flight requests cleanly.
- ``dgrep:`` scopes body search to the active target's directory (the note's
  parent directory on a note page, that folder subtree on a directory home page,
  or the whole project on the project root home page).
- Save frequent queries via **Save Query as View** in the Command Palette to pin
  them under **Saved Views** on the project home page.

.. _search-regex:

Regular Expression Cheat Sheet
------------------------------

Matching is case-insensitive by default, and backslash escapes are preserved:

.. list-table::
   :header-rows: 1

   * - Pattern
     - Meaning
     - Example
   * - ``pi``
     - Contains substring ``pi``
     - ``chapter:pi`` matches ``acpi``, ``API``
   * - ``^pi$``
     - Exact entire field
     - ``chapter:^pi$``
   * - ``\bpi\b``
     - Whole word ``pi``
     - ``chapter:\bpi\b``
   * - ``pi|acpi``
     - Alternation (either)
     - ``chapter:pi|acpi``
   * - ``pi.*`` / ``.*pi``
     - Starts / ends with ``pi``
     - ``chapter:^pi.*``
   * - ``[Pp]i``
     - Character class
     - ``chapter:[Pp]i``
   * - ``(pi|acpi)``
     - Grouping
     - ``chapter:(pi|acpi)``
   * - ``\d+`` / ``\s+``
     - Digits / whitespace
     - ``grep:\d+``
   * - ``\.``
     - Literal dot
     - ``grep:pi\.``

Note: ``\b`` is an ASCII word boundary; for Chinese keywords, write the
characters directly without ``\b``.

Sidebar
=======

Press ``Ctrl/⌘+Alt+D`` for the Directory tree and ``Ctrl/⌘+Alt+F`` for Search
results. The active sidebar mode is remembered per tab and is preserved across
note saves.

- **Directory tree**: clicking a folder name expands or collapses it in place,
  while clicking the ``→`` button at the end of a folder row opens that
  subdirectory's home page; with keyboard focus in the sidebar, use ``j``/``k``
  to move, ``h``/``l`` to collapse/expand, ``o`` to open a directory home page,
  and ``l`` or ``Enter`` to open a note.
- **Search results**: use ``j``/``k`` to move, ``l`` or ``Enter`` to open, and
  ``d`` to return to the directory tree.
- Collapse or expand the sidebar anytime with ``Ctrl/⌘+Alt+B`` (or drag its
  right border to resize; double-click the border to reset to ``280px``).

.. _dir-home:

Project and Directory Home Pages
================================

Both the project root and every subdirectory have a dedicated home page
(reachable via the radial directory graph, the ``→`` button on any folder row in
the sidebar tree, pressing ``o`` on a folder in the sidebar, or ``:to <dir>``).
When viewing a subdirectory home page, the sidebar highlights that folder and
keeps tree navigation active (``j``/``k``, ``h``/``l``, ``o``).

Below the directory summary, the home page **embeds the full untruncated body**
of the directory's default entry note (resolved in order: ``index.rst`` →
``index.md`` → ``README.rst`` → ``README.md``), rendering code blocks, quotes,
tables, Mermaid/draw.io diagrams, and math in full. Press ``o`` or click
**Open as Note →** while on that directory home page to open the entry note as a
standalone editable note page.

Pressing ``:q`` from a note inside a subdirectory returns to the project home
page focused on that subdirectory so you never lose your place in deep trees.

Reading
=======

Rendered pages always support single-key reading navigation (even when editor
Vim mode is off): ``j``/``k`` scroll, ``gg``/``G`` jump to top/bottom, ``/`` and
``?`` search in page, ``n``/``N`` repeat find, and ``PageUp``/``PageDown``
scroll by page.

Split View
==========

Press ``s`` or ``Ctrl/⌘+Alt+S`` to open side-by-side Source + Rendered split
view with synchronized scrolling and in-place preview updates on save. Run
``:diag`` to open Source + Diagnostics split view (mutually exclusive with
Rendered split).

Offline Export
==============

Click **Export ZIP** on a project home page (or run ``nmr export``) to generate
a standalone ``.html.zip`` archive:

- Read-only mobile/offline layout with zero editing clutter
- Bundled JavaScript search index that works even over ``file://`` after
  unzipping
- Clean note pages with collapsible in-page Table of Contents
- Distinct from ``nmr convert``, which converts a single note between Markdown
  and reST

Reading Activity
================

The **My Reading** panel on the project home page tracks notes updated since
your last visit, read/unread status, starred notes and directories, and recently
opened notes in browser ``localStorage`` per project. Incremental saves refresh
these panels automatically without a full page reload.
