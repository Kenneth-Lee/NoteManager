Object Editing
==============

.. _obj-cmd:

Object Command
--------------

Both the **Edit / Insert Object** toolbar button and the ``:object`` command act
on the object at the cursor. Running ``:object`` without arguments detects a
Mermaid diagram, table, math formula, or image reference under the cursor and
opens its dedicated editor (or shows an insertion chooser when the cursor is on
plain text). Passing a type argument creates that object directly—or selects an
editing action for an image under the cursor:

.. code-block:: text

   :object tab       Table (or :object table)
   :object math      LaTeX formula (or :object formula)
   :object mermaid   Mermaid diagram
   :object png       Blank PNG template image
   :object jpg       Blank JPG template image
   :object svg       Blank SVG template image
   :object drawio    Blank draw.io diagram template
   :object           Edit object under cursor, or open creation picker
   :object annotate  Open image annotation editor (cursor on image)
   :object external  Open image in external editor (cursor on image)
   :object internal  Open built-in SVG diagram editor (SVG only)

``:object png`` / ``jpg`` / ``svg`` / ``drawio`` creates a blank template file
in ``_static/`` beside the current note and inserts its Markdown/reST reference
(``:object image`` opens a format chooser). ``:editobject`` is an alias for
``:object``. Once saved, running ``:object`` on an image reference prompts you
to choose **Annotate**, **Built-in Diagram Editor** (for SVG), or **External
Editor**—or jump straight to one with ``:object annotate``,
``:object external``, or ``:object internal``.

.. _obj-table:

Tables
------

Clicking **Edit / Insert Object** automatically dispatches by cursor context:

- On a table → opens the **Table Editor**
- On a formula → opens the **Math Formula Editor**
- On a Mermaid block → opens the **Mermaid Diagram Editor**
- On an image reference → opens the **Image Edit** choice dialog
- Elsewhere → opens the **Insert Object** chooser

The graphical Table Editor supports Markdown pipe tables as well as reST grid
tables and simple tables:

- Insert or delete rows and columns before/after the active cell (preserving at
  least one row and column, plus the header row for Markdown), merge and split
  cells, adjust header row count, set Markdown column alignment, enter
  multi-line cell text, and undo/redo.
- reST grid tables preserve row/column spans; cells with complex multi-block
  reST markup remain safely read-only so structure is never corrupted, and
  concurrent external file edits are checked before writing back.
- Directive tables (``.. list-table::``, ``.. csv-table::``, ``.. table::``) and
  raw HTML tables fall back cleanly to source editing with an explanatory notice.

.. _obj-math:

Math Formulas
-------------

Supports inline and display LaTeX math for both Markdown and reST with live
KaTeX preview and categorized symbol palettes.

.. _obj-mermaid:

Mermaid Diagrams
----------------

Supports Markdown `` ```mermaid `` fences and reST ``.. code-block:: mermaid``
blocks, offering starter templates (flowchart, sequence, class, state, ER, pie,
etc.), parameterized element forms, and live SVG preview.

.. _obj-image:

Images and Annotations
----------------------

Pasting from the clipboard saves the image under ``_static/`` next to the note
and inserts its reference; you can also import local files or HTTP(S) URLs, or
insert blank ``.png`` / ``.jpg`` / ``.svg`` / ``.drawio`` templates.

Hovering over any rendered image reveals three action buttons—**Zoom**,
**Annotate**, and **Edit**:

- **Zoom**: inspect the image in a pan/zoom modal (wheel to zoom, drag to pan),
  preview pixel display widths, and apply the ``width=…px`` / ``:width: …px``
  attribute directly back to the note source (Mermaid diagrams also have a
  view-only Zoom button).
- **Annotate**: draw ellipses, rectangles, arrows, lines, and text callouts in a
  non-destructive sidecar layer (``<image>.ann.svg``) overlaid automatically on
  top of the original image—or export a self-contained combined SVG.
- **Edit**: open the asset in a configured external application from
  ``image_editors`` in ``config.json``::

    "image_editors": {
      ".drawio": "drawio",
      ".svg": "inkscape",
      ".png": ["gimp", "{file}"]
    }

  Unconfigured extensions open in your OS default application. Saving in the
  external editor refreshes the rendered image automatically.

.. _obj-drawio:

draw.io Diagrams
----------------

When Markdown ``![](_static/arch.drawio)`` or reST ``.. image::`` references a
``.drawio`` file, NoteManager **renders the diagram directly in the page** using
the bundled offline draw.io viewer—no manual PNG/SVG export required, including
compressed desktop files and multi-page diagrams (with a page switcher in the
viewer toolbar). Files named ``.drawio.svg`` or ``.drawio.png`` still render as
regular images. ``{width=300px}`` scales the viewer proportionally, and clicking
**Edit** launches the configured ``.drawio`` external editor.
