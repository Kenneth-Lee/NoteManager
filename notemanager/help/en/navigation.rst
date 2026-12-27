Switching Targets
*****************

The ``:to`` command in the colon command bar switches the active target object
within the current browser tab, updating the sidebar, breadcrumb path, and
working directory in place without opening a new tab.

Syntax
======

``:to [target]`` combines an optional project selector with an in-project path:

* ``:to``: return to the **default project** home page.
* ``:to $$``: return to the **Console** (global target). ``$$`` is used instead
  of ``console`` so it never collides with a directory named ``console``.
* ``:to $project``: switch to a project by directory name (exact match first,
  then substring match, showing a picker if multiple projects match).
* ``:to $project/path``: match a project first, then resolve ``path`` inside it.
* ``:to $#index/path``: select a project by zero-based index (e.g. ``:to $#0``,
  ``:to $#1/notes``).
* ``:to path``: resolve ``path`` inside the **default project**.

Paths are relative to the project root and may target either a directory or a
note:

* **Directory**: ``:to dir1/dir2`` opens that subdirectory's home page.
* **Note**: ``:to dir1/dir2/note`` (extensions ``.md``, ``.rst``, ``.txt`` may
  be omitted; if multiple extensions share the same stem, a picker appears).
* **Substring fallback**: when no exact path matches, ``:to`` performs a
  case-insensitive contiguous substring search across relative paths in the
  target project (matching filenames, folder names, or multi-segment substrings
  such as ``:to vim/err``). A unique hit navigates immediately; multiple hits
  open an interactive candidate picker.

Examples
========

.. code-block:: text

   :to
   :to $$
   :to $notes
   :to $notes/dir1/dir2
   :to $#0/dir1/dir2
   :to dir1/dir2
   :to dir1/dir2/note
   :to dir1/dir2/note.rst
   :to vim/err
   :to $note

Resolution Rules
================

* Project names match exact directory basenames first, falling back to
  case-insensitive substring matching. Project numbers start at ``0``.
* Targets without a ``$`` prefix search only within the default project (or
  project ``0`` if no default is configured).
* Exact directory and file paths always take precedence over substring matches.
* Omitted note extensions check ``.md``, ``.rst``, and ``.txt`` only.
* Substring matching checks relative path strings only—never note body text or
  full-text search indexes.
* In the candidate picker, use ``↑``/``↓`` or ``j``/``k`` to select, ``Enter``
  to open, and ``Esc`` to cancel.
* Targets cannot escape the project root via ``..``.
* When nothing matches, the command bar reports the reason without leaving the
  current page.
