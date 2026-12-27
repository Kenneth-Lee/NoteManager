# NoteManager

[简体中文](README.md) | **English**

## Overview

**NoteManager** (`nmr`) is a local-first note management and rendering system built around a lightweight background daemon (`nmrd`), a fast CLI, and a full-featured browser WebUI—giving you complete ownership of your plain-text notes without proprietary lock-in or cloud dependency.

## Philosophy & Design

NoteManager turns any directory of plain `.md` (Markdown), `.rst` (reStructuredText), and `.txt` files into a live-indexed knowledge base:

- **Non-intrusive storage**: Your notes stay untouched on disk. All generated HTML pages, SQLite FTS5 indexes, cross-reference tables, and recycle-bin batches live inside `<project>/.NoteManager/`. Delete `.NoteManager/` at any time and your directory is back to pure text files.
- **Live incremental indexing**: Instead of slow full-site rebuilds (like Sphinx) or manual graph curation, `nmrd` watches your directories in real time and updates only affected pages and indexes whenever you edit files from Vim, VS Code, Emacs, AI agents, or the WebUI.
- **Dual-interface workflow (CLI + WebUI)**: Both interfaces talk to the same `nmrd` daemon over a local socket and stay synchronized via persistent per-window WebSocket connections. Search or open a file from the terminal (`nmr search`, `nmr view`) and view/annotate it immediately in the browser—or edit, paste clipboard screenshots, draw non-destructive SVG callouts, and edit tables/math/Mermaid diagrams directly in the WebUI.
- **Multi-project with zero context switching**: Register multiple independent note directories as projects (`nmr add`), set a default project, or target any project on the fly (`-p` or `:to $project/path`).
- **Bilingual UI (`zh` / `en`)**: Full English and Simplified Chinese interface and built-in help manual (`/help/`), switchable live in `/config` (`"language": "auto" | "zh" | "en"`), via `NMR_LANG=en`, or per command with `nmr --lang en ...`. UI language is strictly orthogonal to note content—Chinese, English, and mixed-language notes render and index identically under either UI language.

## Installation

### Option 1: Install from PyPI / Tool Environment (Recommended)

```bash
pip install NoteManager
# or with uv / pipx:
uv tool install NoteManager
```

### Option 2: Editable Install from Source

```bash
pip install -e .
# or:
uv tool install -e .
```

Requirements: Python >= 3.10 (`docutils`, `Markdown`, `pygments`, and `watchdog` are installed automatically).

### Building Distribution Packages (wheel / sdist)

```bash
pip install build
python -m build
pip install dist/notemanager-*-py3-none-any.whl
```

## Quick Start

### Launch the Daemon and WebUI

```bash
nmr launch
```

`nmr launch` starts `nmrd` in the background (if not already running) and opens the Web Console at `http://localhost:19833/`. Most CLI commands (`nmr view`, `nmr search`, `nmr add`, etc.) also auto-start `nmrd` on demand.

```bash
nmr start               # Start daemon in background
nmr start --restart     # Restart daemon (-r)
nmr stop                # Stop daemon
```

### Watch a Notes Directory

```bash
nmr add /path/to/your/notes
```

NoteManager performs an initial build with live progress output and begins watching for file changes immediately.

### Preview Any File (Managed or Unmanaged)

```bash
nmr view path/to/note.md
nmr view report.rst#L15-30
nmr view --new work notes/plan.md
```

- Files inside a watched project open their indexed project page.
- Files outside watched projects render on the fly as editable temporary pages (`/temp/...`).
- `--id <window-id>` targets a specific open browser tab; `--new <name>` reuses an existing named tab in place or opens a new one; bare `--new` opens an auto-named tab (automatically reusing the oldest clean auto-named tab once `max_windows` is reached).

## Common CLI Commands

```bash
nmr status                          # Show daemon status, watched projects, and connected WebUI windows
nmr list                            # List watched directories
nmr add <dir>                       # Add and build a watched directory
nmr remove <dir>                    # Stop watching a directory and remove its .NoteManager/ folder
nmr rebuild [-p project] [--full]   # Incremental catch-up rebuild (or --full rebuild)
nmr reload                          # Reload live settings from ~/.NoteManager/config.json
nmr set-default-project [project]   # View or set default project (alias: default)
nmr set-default-window [window-id]  # View or set default browser window (alias: main)
nmr search <query> [-p project]     # Search indexes and display results in WebUI + terminal
nmr searche <query> [-p project]    # Interactive terminal search that opens selection in $EDITOR
nmr view <file> [--id ID] [--new]   # Open note or source file in WebUI
nmr check <file> [--only math|mermaid] # Validate Markdown / reST / Mermaid / LaTeX syntax
nmr diag [file-or-quickfix.txt]     # Show build diagnostics or open a Vim quickfix review list in WebUI
nmr convert <note> --to md|rst      # Convert a single note between Markdown and reST (with assets zip)
nmr export [-p project] [-o out.html.zip] # Export standalone offline/mobile read-only HTML zip
nmr temp [list|clean|clear|delete]  # Manage temporary rendered page records
nmr skill [install|uninstall|status]# Install bundled Agent Skills (nmr & refer-to-code)
nmr desktop [install|uninstall|status|icon] # Windows desktop shortcut, Explorer context menu, and user PATH
nmr --lang en <command>             # Override UI language for a single command
```

### Git-Style Command Aliases

Define custom subcommand shorthands in `/config` (**Command Aliases**) or `~/.NoteManager/config.json`:

```json
{
  "alias": {
    "tv": "view --new tmp",
    "ts": "search --new tmp"
  }
}
```

Aliases take effect immediately without restarting `nmrd`: run `nmr tv README.md` in your terminal or `:nmr tv %` in the WebUI command bar.

## Key WebUI Capabilities

- **Built-in Help Manual (`/help/`)**: Press `:` and run `help` (or click `?` in the top-right corner) from any page to open the read-only built-in documentation in English or Chinese. Press `q` to close.
- **Unified Search & Command Palette (`Ctrl/⌘+K`)**: Query across `chapter:`, `label:`, `index:`, `dtag:`, `fn:`, `grep:`, and `dgrep:` with full regular expression support, and save frequent searches as one-click **Saved Views**.
- **Project & Subdirectory Home Pages**: Visual radial directory hierarchy graph, auto-extracted topics, core & recently updated documents, **My Reading** activity tracker, and full untruncated embedding of directory entry notes (`index.rst` / `index.md` / `README.rst` / `README.md`).
- **Dual-Mode CodeMirror Source Editor**: Switch freely between standard editing and **Vim mode** (`:w`, `:wq`, `:w <file>`, `gq` text/table formatting, `J` CJK-aware line join, section & marker folding, color schemes, abbreviations) plus side-by-side synchronized **Split View** (`Ctrl/⌘+Alt+S`) and one-click **External Editor** launch (`Ctrl/⌘+Alt+E`).
- **Visual Object Editors**: Context-aware graphical editors (`:object`) for Markdown/reST tables (including row/column spans in reST grid tables), KaTeX math formulas, Mermaid diagrams, clipboard image pasting, non-destructive `.ann.svg` image callout annotations, built-in SVG diagram editing, and offline self-hosted `.drawio` rendering.
- **Diagnostics & Quickfix Review Mode**: Inspect build-time markup warnings or load Vim quickfix lists (`nmr diag LOC-*.txt`) to step through review items across files with automatic anchor line relocation.
- **Configuration & Live Appearance (`/config`)**: Configure UI language, default project, max windows, command aliases, network ports/socket, external editors, and live typography/color/background themes without rebuilding projects.
- **Ignore Rules (`.nmrignore`)**: Gitignore-style patterns at the project root to exclude build outputs or third-party files from both note scanning and asset cleanup.

## Bundled Agent Skills

Install the built-in AI coding agent skills (`nmr` and `refer-to-code`) into `~/.agents/skills/` (or `.agents/skills/` in the current project):

```bash
nmr skill install
nmr skill install --project
```

These pure-Markdown instruction files teach AI assistants how to preview analysis reports with `#L` source links via `nmr view`, silently self-check generated Mermaid/LaTeX markup via `nmr check`, and deliver multi-location review checklists via `nmr diag`.

## Windows Desktop Integration & Standalone Installer

On Windows, `nmr desktop install` sets up per-user integration without administrator privileges:

- `icon`: Desktop shortcut (`NoteManager.lnk`) with the multi-resolution NoteManager mascot icon
- `context-menu`: Explorer right-click **Open in NoteManager** for `.md`, `.rst`, and `.txt` files
- `path`: Adds the `nmr` launcher directory to the current user's `PATH`
- `startup`: Optional user-login startup entry

For Windows machines without Python pre-installed, see `installer/` for the standalone Inno Setup installer.

## Directory Layout

Inside each watched project:

```text
<project>/.NoteManager/
├── index.db                # Incremental SQLite + FTS5 index database
├── html/                   # Rendered static site preserving directory structure
│   ├── index.html          # Project overview & radial directory graph
│   ├── topics.html         # Full topic directory
│   ├── _index/             # JSON fallbacks (search, tags, labels, relations, assets)
│   └── _static/            # Runtime JS, CSS, KaTeX, Mermaid, draw.io viewer
├── trash/                  # Recoverable deleted notes and orphan asset batches
└── status.json             # Build statistics
```

Per-user global state:

```text
~/.NoteManager/
├── config.json             # Global settings, watched directories, appearance, aliases
├── daemon.json             # Active daemon PID, transport, and ports
├── help/                   # Lazily built zh / en built-in help projects
└── daemon.log              # Background daemon log
```
