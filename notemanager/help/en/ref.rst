Indexes
*******

In NoteManager, an "index" is not a single static page—it is a set of structured
facts extracted automatically from your notes. Every category can be queried in
the sidebar search box using a prefix and browsed in dedicated UI panels:

.. list-table::
   :header-rows: 1
   :widths: 20 40 40

   * - Category
     - What It Is / How It Is Extracted
     - Where to Browse It
   * - Section headings (``chapter:``)
     - Every Markdown and reST heading
     - Sidebar TOC on note pages; labeled **Section** in search results
   * - Anchor labels (``label:``)
     - reST ``.. _name:`` targets for cross-note ``:ref:`name``` links
       (Markdown links directly to file paths instead)
     - **References** panel on note pages (outgoing & incoming links)
   * - Index terms (``index:``)
     - Explicit subject terms declared via reST ``.. index::`` or
       ``:index:`term```
     - Topics area on project home page; ``index:`` search prefix
   * - Document tags (``dtag:``)
     - Document-level tags from reST ``:dtag:`tag```, Markdown YAML ``tags:``,
       or inline ``#hashtags``
     - Tag filter chips on project home page; ``dtag:`` search prefix
   * - File / folder names (``fn:``)
     - Note filenames and directory names (directory hits open the directory
       home page; ``fname:`` is a legacy alias)
     - Sidebar search results and Command Palette
   * - Body blocks (``grep:``)
     - Rendered block text (paragraphs, code blocks, list items) with regex
       support (e.g. ``grep:\bpi\b``); ``dgrep:`` restricts to the current
       directory subtree
     - Sidebar search results view (``Ctrl/⌘+Alt+F``)
   * - Document relations
     - Outgoing links, backlinks, same-folder siblings, and related notes
     - **Document Relations** panel at the bottom of note pages
   * - Reading activity
     - Last reading position, notes updated since last visit, unread/read status,
       and stars
     - **My Reading** panel on the project home page

All prefixes accept case-insensitive regular expressions. Frequently used
queries can be saved via **Save Query as View** in the Command Palette and
replayed in one click under **Saved Views** on the project home page.

From the terminal, ``nmr search`` uses the exact same query syntax and can push
results straight to a chosen WebUI window.

You can also embed search queries directly as link targets inside watched
project notes—at build time, NoteManager resolves them to static line-anchored
links (navigating directly on a unique hit, offering a candidate menu on
multiple hits, or logging a diagnostic if unmatched):

.. code-block:: text

   `Description <grep:pattern>`_    reST syntax
   [Description](dtag:Math)         Markdown syntax

Note: use plain link syntax (not ``:ref:``) when writing dynamic search links.

``:help <topic>`` matches built-in help page titles and headings (e.g.
``:help hotkeys``, ``:help indexes``).
