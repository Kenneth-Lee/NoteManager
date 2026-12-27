NoteManager WebUI
*****************

:index:`NoteManager` (abbreviated as :index:`nmr`) provides two complementary
interfaces: the :index:`CLI` (command-line interface) and the :index:`WebUI`
(browser interface). Since you are reading this manual, you are currently in the
WebUI. To view CLI usage from a terminal, run ``nmr --help``.

The WebUI and CLI work hand-in-hand—for example, running ``nmr view mynote.md``
from the terminal renders and opens that Markdown file inside the WebUI.

Quick Start
===========

The basic workflow is: run ``nmr launch``, open ``http://localhost:19833/`` in
your browser, add a directory of notes as a watched project on the Console, and
open any note. Press ``:`` and enter ``help`` at any time to open this manual;
``:help <topic>`` jumps directly to the best-matching help page.

On Windows, if you installed desktop integration (enabled by default in the
installer), double-clicking the NoteManager desktop icon launches the WebUI
directly.

``nmr launch`` starts the background service (:index:`nmrd`, the
:index:`NoteManager Daemon`) via ``nmr start`` if it is not already running. As
long as ``nmrd`` is running, the WebUI is available at
``http://localhost:19833/``.

Most WebUI-linked CLI commands start ``nmrd`` automatically when needed—for
example, ``nmr view xxx.md`` starts the daemon transparently if it is not
running. You can stop it explicitly with ``nmr stop``, though leaving it idle in
the background uses minimal memory, and you do not need to configure a boot
service because any command starts it on demand.

At its simplest, ``nmr`` renders ``.md``, ``.rst``, and ``.txt`` files in the
browser as a live previewer. On a multi-monitor setup, keep your browser on one
screen and your text editor on another: every time you save, the browser
refreshes immediately with full support for images, tables, Mermaid diagrams,
syntax-highlighted code blocks, draw.io diagrams, and KaTeX math.

More importantly, ``nmr`` is a local-first **note manager**. Your notes remain
plain ``.md`` / ``.rst`` / ``.txt`` files on disk. When you register a folder as
a watched **project**, ``nmr`` tracks file changes in real time and maintains
indexes so you can jump to any note or section instantaneously.

``nmr`` stays out of your way: every generated artifact lives inside the
project's ``.NoteManager/`` subdirectory. Removing a project from monitoring
deletes only ``.NoteManager/``, leaving your notes and directory structure
completely untouched; nothing is uploaded or shared externally.

``nmr`` indexes your project across section headings (``chapter:``), index terms
(``index:``), anchor labels (``label:``), document tags (``dtag:``), rendered
body blocks (``grep:``), file or directory names (``fn:``), recent reading
activity, and stars. Run ``nmr search Linux`` in the terminal or type ``Linux``
into the WebUI search bar, or filter by category such as ``dtag:Linux``,
``chapter:Linux``, or ``grep:Linux``. All queries accept regular expressions
(e.g. ``chapter:Linux.*Study``).

You are free to write notes in any editor—Notepad, Vim, Emacs, VS Code, Android
Studio, or AI coding agents. Any file inside a watched folder is indexed
automatically; files outside watched folders can still be rendered on the fly
with ``nmr view xxx.md`` or syntax-checked with ``nmr check xxx.rst``. For
example, in Vim you can run ``!nmr view %`` to preview the current buffer, or
install the bundled Agent Skills via ``nmr skill install`` so TUI/CLI AI agents
can display reports and run syntax checks through ``nmr``.

When you spot a typo or want to jot down an idea while reading, the WebUI also
includes a built-in CodeMirror source editor with Markdown/reST syntax
highlighting, formatting, direct clipboard image pasting, non-destructive SVG
image annotations, and one-click external editor launching for both notes and
images.

In fact, this built-in help manual is itself a packaged ``nmr`` project—browsing
and searching it works just like any note project, with three small differences:

* Help pages are read-only.
* Help opens in a dedicated window named ``nm-help`` and can be closed quickly
  with ``q``.
* Running ``:help <topic>`` from any page searches help headings and jumps
  directly to a unique match.


How It Works
============

``nmr`` follows the classic Unix philosophy: do one job well and compose cleanly
with your existing tools rather than locking your notes into a proprietary
silo.

Instead of embedding third-party ecosystems as plugins, ``nmr`` watches plain
directories. A watched folder can simultaneously be an Obsidian vault, part of a
Sphinx documentation tree, one or more Git repositories, or a cloud-synced
folder. Files created by other tools that you do not want ``nmr`` to index can
be excluded via :ref:`chapter:.nmrignore`.

``nmr`` is also content-focused rather than WYSIWYG for prose—like LaTeX, you
write structured text without micromanaging layout—while still offering visual
editors where visual interaction genuinely shines, such as pasting screenshots,
drawing circle/arrow callouts over images, or editing tables, math formulas, and
Mermaid diagrams.

Both the GUI and CLI are first-class citizens: use whichever is faster for the
task at hand. Spotting a term in a terminal and running ``nmr search myword`` is
faster than switching windows and copy-pasting; clicking **Annotate** on a
diagram to circle an error is faster than editing coordinates by hand.

This also pairs naturally with AI agents: ask an agent to write a code analysis
report in Markdown/reST with ``#L`` source line links and open it via
``nmr view``, or ask it to write a Vim quickfix review list and open it via
``nmr diag review_report.txt`` so you can step through each location in split
view just like IDE compiler diagnostics.

WebUI Windows
-------------

Because the WebUI runs in a web browser, you can keep multiple browser windows
or tabs open at once. Every open tab maintains a persistent WebSocket connection
to ``nmrd``—even when backgrounded or minimized, tabs remain continuously online
(there is no "offline background tab" state). Each tab has a unique
:index:`window ID`, and the first window opened becomes the
:index:`default window`.

The window ID appears in the browser tab title (``nmr: nm-xxxxx — Page Title``)
and in the top ``Page: nm-xxxxx`` badge on note pages (click it to copy the ID
for CLI flags). If you duplicate a browser tab or restore a closed tab, the
WebSocket handshake automatically assigns a fresh ID to the duplicate so every
window ID maps to a single tab.

When running WebUI-linked CLI commands (``nmr view``, ``nmr search``,
``nmr diag``), you can control which window receives the action (all deliveries
wait synchronously for navigation acknowledgment):

* **No window flag**: delivers to the current default window, or opens a new
  browser tab if no window is online.
* ``--id <window-id>`` (unique prefix accepted): delivers to that specific
  connected window immediately; if the window was closed or fails to respond,
  the command exits with an error rather than silently opening a new tab.
* ``--new <window-id>`` (e.g. ``nmr view --new tmp a.md``): if a window named
  ``tmp`` is already online, reuses it in place; otherwise opens a new tab named
  ``tmp``. User-named windows are exempt from the window count limit and are
  never evicted by automatic window reuse.
* ``--new`` (without a name; place at the end of the command or write
  ``--new=`` before positional arguments): opens a new auto-named window (or
  reuses the oldest clean auto-named window once the window limit is reached).

:index:`Window Limit`
~~~~~~~~~~~~~~~~~~~~~

The number of auto-named windows is bounded by ``max_windows`` (default ``6``,
``0`` for unlimited; configurable live on ``/config``). When opening a new
auto-named window, ``nmrd`` counts currently online :index:`counted windows`—
only auto-named (``nm-…``) project note pages and temporary pages. Fixed pages
(``nm-help``, Console, project home pages) and custom-named windows
(``--new <name>``) are never counted or evicted. Once the limit is reached,
``nmrd`` reuses the least-recently-active counted window **without unsaved
changes**, navigates it in place, and rotates its window ID. ``nmr status``
displays all connected windows along with ``counted windows N/limit``.

Use ``nmr set-default-window [id]`` and ``nmr set-default-project [project]`` to
inspect or switch defaults (legacy names ``nmr main`` and ``nmr default`` remain
supported). If you frequently target a named window, define a
:ref:`command alias <cmd-alias>` under ``alias`` in ``/config`` or
``~/.NoteManager/config.json`` (e.g. ``"tv": "view --new tmp"``), then run
``nmr tv mynote.md``.

WebUI Layout
------------

The WebUI has three page types:

* **Console** (``/``): global project list, directory management, and daemon
  logs; press ``:`` to open the Console command bar.
* **Project pages**: consist of a :index:`sidebar` (directory tree or search
  results) and an :index:`info pane` (Rendered view, Source editor, Diagnostics,
  or side-by-side Split view). Hotkeys follow the active focus region, while
  colon commands share a unified command table; see
  :doc:`Hotkeys and Commands <hotkey_cmd>`.
* **Help / Temporary pages**: standalone single-file pages. Help pages are
  read-only; temporary pages display a **Temp Render** badge, can edit and save
  their underlying source file directly, and are listed at **All temp pages**
  (``/temp/``), where stale records can be cleaned without touching open pages
  or source files.

Example of a project page layout:

.. image:: _static/nm-paste-index-20261215-101925-69de338f.png
   :alt: NoteManager project page layout


Current Target Object
---------------------

Buttons, hotkeys, and colon commands act on the currently selected target
object, organized hierarchically:

* **Global**: the Console (``/``)
* **Project**: a watched root directory
* **Subdirectory**: a folder inside a project
* **Note**: a document file inside a directory

On project pages, the top of the sidebar shows the active :index:`target tree`
from the project root down to the current target.

In the sidebar directory tree, clicking a folder name expands or collapses that
folder without leaving your current page. To open a subdirectory's own home
page, click the ``→`` button on the right of the folder row (or focus the
sidebar, select the folder, and press ``o``), click a node in the radial
directory graph on the project home page, or press ``Alt+↑``
(``Ctrl/⌘+Alt+U``) from a note page to move up to its parent directory.

When the current target is a directory, the sidebar highlights that folder and
the right pane displays the directory overview together with the **full
untruncated** rendered body of its default index note. Press ``o`` or click
**Open as Note →** on the directory home page to open that index note as an
editable standalone note page.

A directory's :index:`index note` is selected automatically in priority order:

* ``index.rst``
* ``index.md``
* ``README.rst``
* ``README.md``

Most pages support the Vim-like :index:`colon command line` (activated with
``:``). Commands that use a working directory resolve it from the active target:

* **Global**: user's home directory
* **Project**: project root directory
* **Subdirectory or Note**: that subdirectory (or the note's parent directory)

The ``:to`` command is the fastest way to switch targets in place, supporting
exact paths and case-insensitive path substring matching with an interactive
picker; see :doc:`Switching Targets <navigation>`.

Finding Help
============

Click the ``?`` help button or run ``:help [topic]`` from any colon command bar,
and press ``q`` or ``:q`` when done.

Help always opens in the dedicated ``nm-help`` window. Topic queries match
headings, labels, index terms, filenames, or command names, and support
``chapter:``, ``label:``, ``index:``, and ``fname:`` prefixes.

Feature Guide
=============

* :doc:`Hotkeys and Commands <hotkey_cmd>`: unified command table,
  global/sidebar/reading/editor keybindings, ``:nmr``, and custom command
  aliases (``alias``).
* :doc:`Switching Targets <navigation>`: ``:to`` syntax for jumping between the
  Console, projects (``$name`` / ``$#index``), directories, and notes.
* :doc:`Workspace and Reading <workspace>`: search prefixes & regex cheat sheet,
  sidebar tree & subdirectory home pages, reading keys, split view, offline ZIP
  export, and reading activity.
* :doc:`Editor <editor>`: Normal vs. Vim modes, saving & ``:w <file>``, editor
  settings, ``gq`` formatting, folding, and external editors.
* :doc:`Object Editing <objects>`: graphical editors for tables, LaTeX math,
  Mermaid diagrams, images (paste, import, SVG annotations, asset cleanup), and
  draw.io diagrams.
* :doc:`Indexes <ref>`: how headings, labels, index terms, document tags, file
  names, body blocks, relations, and reading states are extracted and queried.
* :doc:`Note Format Conventions <note_format>`: cross-note references, tags,
  math, code & quote frames, Mermaid, ``.nmrignore``, and Diagnostics /
  Quickfix workflows.
* :doc:`Settings, Templates, and Assets <setting>`: Config Editor (``/config``),
  UI language, window limit, command aliases, appearance & themes, note
  templates, assets, and exports.

Version
=======

The active ``nmr`` version number is shown in the Console header (which may
include unreleased development commits on top of the last tagged release). See
:doc:`Version History <history>` for detailed changelog entries.
