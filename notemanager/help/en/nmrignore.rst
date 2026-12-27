.nmrignore
==========

Place a ``.nmrignore`` file in your project's root directory to exclude files
and directories that ``nmr`` should not treat as notes or managed assets.
Ignored paths are omitted from the sidebar tree, search indexes, cross-reference
tables, asset cleanup lists, and HTML builds.

Currently **only the root-level** ``.nmrignore`` is read; nested ``.nmrignore``
files in subdirectories have no effect (do not confuse ``.nmrignore`` with
``.NoteManager/``, which stores generated build artifacts).

The syntax is a clean subset of ``.gitignore``, one pattern per line:

- Blank lines and lines starting with ``#`` are comments.
- Shell wildcards ``*``, ``?``, and ``[...]`` are supported (e.g. ``*.tmp``,
  ``build*``, ``draft-?.rst``).
- A leading ``/`` anchors the pattern to the project root (``/build`` ignores
  only root-level ``build``, not ``sub/build``).
- A pattern without ``/`` matches files or directories of that name at **any
  depth** (``build`` ignores every ``build`` directory).
- A trailing ``/`` matches directories only (``build/``).
- A leading ``!`` negates an earlier ignore rule (e.g.
  ``!private/keep-me.rst``).
- **Ignoring a directory ignores everything inside it** (``build`` excludes
  ``build/x.rst`` as well).

Differences from ``.gitignore``: ``**`` recursive globs are not needed because
``*`` already matches across path segments; ``\`` escaping and trailing-space
semantics are not used. Rules are evaluated in order, with later rules
overriding earlier ones.

Editing ``.nmrignore`` takes effect live without restarting ``nmrd``: the file
watcher incrementally updates only the affected notes. If a rule change affects
only non-note assets (such as ``_static`` images), ``nmr rebuild`` refreshes
indexes and overview data without rewriting note HTML pages.
