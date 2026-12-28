Hotkeys and Commands
********************

NoteManager uses a unified hotkey and command model across the WebUI so the same
concept maps to consistent keys and commands everywhere, adapting cleanly to the
capabilities of the active page and focus region.

Borrowing from Vim's modal design: when the CodeMirror source editor has focus,
the editor owns typing keys; when focus is outside text inputs, single-key
navigation shortcuts become active; and layout/cross-pane actions use modifier
chords so they work regardless of focus.

When Vim mode is enabled in the source editor, Vim ex commands and WebUI colon
commands share one command bar. When Vim mode is off, ``:`` types a colon in the
editor, and clicking the toolbar command-line icon (**Open command line (:)**)
opens the same unified command bar.

.. _global-hotkeys:

Keybindings: Global
===================

These modifier shortcuts control page layout and work even when the source
editor has focus:

.. list-table::
   :header-rows: 1

   * - Shortcut
     - Action
   * - ``Ctrl/⌘+Alt+1`` / ``2`` / ``3``
     - Switch to Rendered / Source / Diagnostics tab
   * - ``Ctrl/⌘+Alt+C``
     - Switch to Source tab (alias for ``2``)
   * - ``Ctrl/⌘+Alt+D`` / ``F``
     - Show Directory tree / Search results in sidebar
   * - ``Ctrl/⌘+Alt+S``
     - Toggle side-by-side Split view
   * - ``Ctrl/⌘+Alt+E``
     - Open current source file in external editor
   * - ``Ctrl/⌘+Alt+B``
     - Collapse / expand sidebar
   * - ``Ctrl/⌘+Alt+,``
     - Open Editor Settings dialog
   * - ``Ctrl/⌘+Alt+G`` / ``Ctrl/⌘+Alt+Shift+G``
     - Format current line or selection / force formatting scheme chooser
   * - ``Ctrl/⌘ K``
     - Open Command Palette
   * - ``Alt+↑`` / ``Ctrl/⌘+Alt+U``
     - Go up to project/directory home page and highlight current folder

Tab switching deliberately uses ``Ctrl/⌘+Alt+1/2/3`` rather than bare ``1/2/3``
so you can switch straight out of the Source editor without typing digits into
your note.

.. _sidebar-hotkeys:

Keybindings: Sidebar
====================

The sidebar is an independent focus region alongside the info pane. When focus
is in the sidebar:

- ``j`` / ``k``: move down / up
- ``h`` / ``l``: collapse / expand directory (``l`` on a note opens it)
- ``o``: open the selected directory's home page (or open the selected note)
- ``Enter``: open highlighted item
- ``/``: focus sidebar search input
- ``d`` / ``f``: switch sidebar between Directory tree and Search results

When focus is in the note body, ``j`` / ``k`` scroll the note rather than moving
the sidebar selection.

.. _project-hotkeys:
.. _overview-hotkeys:
.. _render-hotkeys:
.. _diag-hotkeys:
.. _split-hotkeys:

Keybindings: Info Pane
======================

When the info pane has focus (outside CodeMirror), keys act on the active view:

.. list-table::
   :header-rows: 1

   * - Key
     - Project / Directory Home
     - Rendered Reading
     - Diagnostics / Quickfix
   * - ``j`` / ``k``
     - Move in sidebar tree
     - Scroll down / up
     - Next / previous issue
   * - ``h`` / ``l``
     - Collapse / expand folder
     - N/A
     - N/A
   * - ``Enter``
     - Open selected note
     - N/A
     - Jump to source line
   * - ``n`` / ``p``
     - N/A
     - Next / previous find match
     - Next / previous issue
   * - ``/`` / ``?``
     - Focus search box
     - In-page forward / backward find
     - N/A
   * - ``o``
     - Open selected directory home; if already on it, open its index note as a standalone note
     - N/A
     - N/A
   * - ``c``
     - N/A
     - Switch to Source tab
     - N/A
   * - ``d`` / ``f``
     - N/A
     - Sidebar Directory / Search results
     - N/A
   * - ``s`` / ``e`` / ``u``
     - N/A
     - Split view / External editor / Up to parent directory
     - N/A
   * - ``PageUp`` / ``PageDown``
     - N/A
     - Scroll full page
     - N/A
   * - ``gg`` / ``G``
     - N/A
     - Top / bottom of page
     - N/A

When Vim mode is enabled, Rendered view also accepts ``Ctrl-U/B`` and
``Ctrl-D/F`` for half/full-page scrolling.

.. _editor-hotkeys:
.. _source-hotkeys:

Keybindings: Editor
===================

Inside CodeMirror, native editor bindings and Vim mode take precedence and
single-key page shortcuts are suspended. Commands remain accessible via ``:``.
See :doc:`Editor <editor>` for full details.

.. _cmd-namespace:

Unified Command Table
=====================

All colon commands come from a single command table (in addition to built-in
CodeMirror Vim ex commands):

.. list-table::
   :header-rows: 1

   * - Command
     - Action
     - Context
   * - ``q`` / ``quit``
     - Close or step back: closes Help/Temp tab, returns Note page to project home, exits Source back to Rendered
     - All pages
   * - ``to [target]``
     - Switch target object in place; see :doc:`Switching Targets <navigation>`
     - All pages
   * - ``config``
     - Open Config Editor (``/config``)
     - All pages
   * - ``w`` / ``write``
     - Save current source, or write buffer to ``<file>``
     - Source editor (explains why if read-only)
   * - ``wq`` / ``x``
     - Save and leave Source view (``x`` writes only if dirty)
     - Writable Source editor
   * - ``split``
     - Toggle Source + Rendered split (or Source + Diagnostics split from Diagnostics tab)
     - Project pages with source
   * - ``diag [line]``
     - Open Diagnostics split view, optionally jumping to line
     - Project pages with diagnostics
   * - ``sync``
     - Toggle synchronized scrolling in split view
     - Source / Split view
   * - ``external`` / ``ext``
     - Open current source file in external editor
     - Pages with an external-editable source file
   * - ``next`` / ``cn`` / ``n``
     - Next diagnostic / quickfix item (does not wrap at end)
     - Diagnostics / Quickfix
   * - ``prev`` / ``cp`` / ``p``
     - Previous diagnostic / quickfix item
     - Diagnostics / Quickfix
   * - ``first`` / ``cfirst``
     - First diagnostic / quickfix item
     - Diagnostics / Quickfix
   * - ``last`` / ``clast``
     - Last diagnostic / quickfix item
     - Diagnostics / Quickfix
   * - ``goto [n]`` / ``cc``
     - Jump to diagnostic item ``n``
     - Diagnostics / Quickfix
   * - ``filter [level]``
     - Toggle severity filter (lists active filters when called without argument)
     - Diagnostics / Quickfix
   * - ``set quickfix_level=ewi``
     - Show severities ``e`` (error), ``w`` (warn), ``i`` (info); shorthand ``qfl``
     - Diagnostics / Quickfix
   * - ``abandon`` / ``qa``
     - Exit quickfix list mode back to per-note diagnostics
     - Quickfix mode
   * - ``help`` / ``h`` / ``vimhelp``
     - Open built-in help, optionally for a topic
     - All pages
   * - ``object [kind]`` / ``editobject [kind]``
     - Edit object at cursor or create ``tab``/``math``/``mermaid``/``png``/``jpg``/``svg``/``drawio``; see :doc:`Object Editing <objects>`
     - Writable pages with source
   * - ``sidebar`` / ``sb``
     - Toggle sidebar (``on|off``)
     - Pages with sidebar
   * - ``nmr <subcommand>``
     - Run an ``nmr`` CLI subcommand from the browser
     - All pages
   * - ``convert`` / ``exportmd`` / ``exportrst``
     - Convert single note between Markdown and reST
     - Pages with source file

``:help`` topics accept ``chapter:``, ``label:``, ``index:``, and ``fname:``
prefixes (e.g. ``:help chapter:Diagnostics``), as well as command names like
``:help :q``, ``:help :nmr add``, or ``:help :alias``.

.. _console-cmd:

Console Command Bar
===================

The Console (``/``) has no active project or note; press ``:`` to run global
commands:

- ``help [topic]``: open built-in help (lists Console commands when omitted)
- ``nmr <subcommand>``: run CLI commands such as ``nmr add ~/notes``,
  ``nmr remove ~/notes``, or ``nmr rebuild`` (no bare ``add``/``remove``
  shorthands on Console)
- ``to [target]``: jump to a project, directory, or note; ``config``: open
  ``/config``
- ``Esc`` closes the bar; ``↑`` / ``↓`` browse command history

.. _nmr-cmd:

``:nmr`` Subcommands
====================

``:nmr`` spawns an ``nmr`` subprocess on the host and streams its output live in
a dialog (with a **Terminate** button). Pipes, redirection, and shell syntax are
disallowed; ``stop``, ``remove``, ``reload``, and ``desktop`` ask for
confirmation first. Common subcommands:

- ``nmr view <file> [--id win] [--new [win-id]] [--temp]``: open a file in the
  default, specified, or new window (supports ``file#L11-28`` line anchors and
  unmanaged files; ``--temp`` forces standalone temporary rendering). Because
  all open tabs stay connected over WebSocket, ``--id`` errors immediately if a
  window is closed, while ``--new <win-id>`` reuses an existing named window in
  place or opens a new one.
- ``nmr search <query> [-p project] [-c|--cli | -w|--web] [--id win] [--new [win-id]]``:
  run a single search inside ``nmrd`` and, by default, both show/navigate results
  in the WebUI (auto-jumping to the first hit when a single note matches) and
  print matches in the terminal; ``-c/--cli`` prints in the terminal only
  without touching browser windows, while ``-w/--web`` drives the WebUI only
  without printing match lines. ``nmr searche <query>`` interactively opens a
  match in ``$EDITOR`` from a terminal.
- ``nmr diag <file-or-list>``: print build-time diagnostics for a note, or
  register and open a Vim quickfix list in the WebUI (``--list`` / ``--drop ID``
  manage ad-hoc lists).
- ``nmr check <file>``: check Markdown/reST/Mermaid/LaTeX syntax from the CLI.
- ``nmr status`` / ``nmr reload`` / ``nmr rebuild [--full] [-p project]`` /
  ``nmr add`` / ``nmr remove``: inspect status & windows, reload live config
  keys, run tiered/full rebuilds, and add/remove watched directories.
- ``nmr set-default-window [id]`` / ``nmr set-default-project [project]``: view
  or set the default window or project (legacy ``main`` / ``default``).
- ``nmr convert <file> --to md|rst``: convert a single note (``%`` expands to
  the current note path when invoked from a page).
- ``nmr temp list|clean|clear|delete <pattern>``: list or clean temporary page
  HTML/metadata records without touching source files or currently open temp
  pages (``delete '*'`` clears all closed records).
- ``--lang zh|en``: override UI output language for a single CLI invocation.

Inside page command bars, ``:nmr`` expands two placeholders:

- ``%``: current note's source path (e.g. ``:nmr check %``,
  ``:nmr view % --new tmp``)
- ``#``: current window ID (e.g. ``:nmr view % --id #``)

.. _cmd-alias:

Command Aliases (``alias``)
---------------------------

Like Git's ``[alias]``, you can define short aliases for frequently used ``nmr``
subcommand prefixes. Both entry points stay in sync and **take effect
immediately without restarting** ``nmrd``:

1. In the Config Editor (``/config`` or ``:config``), click **Add Alias** in the
   **Command Aliases** card, fill in the alias name and expansion, and click
   **Save** in the bottom bar; or
2. Edit the ``"alias"`` object directly in ``~/.NoteManager/config.json``
   (``"aliases"`` is also accepted):

   .. code-block:: json

      {
        "alias": {
          "tv": "view --new tmp",
          "ts": "search --new tmp",
          "tvt": "tv --temp"
        }
      }

Once saved, running ``nmr tv mynote.md`` in a terminal or ``:nmr tv %`` in a
page command bar expands before argument parsing to
``nmr view --new tmp …``. Configured aliases also appear at the bottom of
``nmr --help``.

Rules and safeguards:

- Quoted arguments (e.g. ``search --project "My Notes" --new tmp``), string
  arrays (``["view", "--new", "tmp"]``), and chained aliases (``tvt`` →
  ``tv --temp`` → ``view --new tmp --temp``) are supported.
- Aliases only expand to internal ``nmr`` subcommand prefixes; extra arguments
  passed at invocation time are appended in order.
- Built-in subcommands (such as ``view`` or ``status``) cannot be overridden,
  ``!`` shell commands and pipe/redirection operators are rejected, and unknown
  target subcommands or circular alias chains are caught during validation.
