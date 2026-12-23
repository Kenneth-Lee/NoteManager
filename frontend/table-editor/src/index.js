import { Editor, Extension } from '@tiptap/core'
import Document from '@tiptap/extension-document'
import Paragraph from '@tiptap/extension-paragraph'
import Text from '@tiptap/extension-text'
import { Table, TableRow, TableCell, TableHeader } from '@tiptap/extension-table'
import { history, undo, redo } from '@tiptap/pm/history'
import { CellSelection, TableMap, selectedRect } from '@tiptap/pm/tables'

function withCellMeta(Base) {
  return Base.extend({
    addAttributes() {
      const parent = this.parent ? this.parent() : {}
      return Object.assign({}, parent, {
        nm_kind: {
          default: 'inline',
          parseHTML: (element) => element.getAttribute('data-nm-kind') || 'inline',
          renderHTML: (attributes) => (
            attributes.nm_kind && attributes.nm_kind !== 'inline'
              ? { 'data-nm-kind': attributes.nm_kind }
              : {}
          ),
        },
        nm_blocks: {
          default: null,
          parseHTML: (element) => {
            const raw = element.getAttribute('data-nm-blocks')
            if (!raw) return null
            try { return JSON.parse(raw) } catch (e) { return null }
          },
          renderHTML: (attributes) => (
            attributes.nm_blocks
              ? { 'data-nm-blocks': JSON.stringify(attributes.nm_blocks) }
              : {}
          ),
        },
        nm_raw: {
          default: null,
          parseHTML: (element) => element.getAttribute('data-nm-raw'),
          renderHTML: (attributes) => (
            attributes.nm_raw != null ? { 'data-nm-raw': String(attributes.nm_raw) } : {}
          ),
        },
        nm_readonly: {
          default: false,
          parseHTML: (element) => element.getAttribute('data-nm-readonly') === 'true',
          renderHTML: (attributes) => (
            attributes.nm_readonly ? { 'data-nm-readonly': 'true' } : {}
          ),
        },
      })
    },
  })
}

const NmTableCell = withCellMeta(TableCell)
const NmTableHeader = withCellMeta(TableHeader)

const NmHistory = Extension.create({
  name: 'nmHistory',
  addProseMirrorPlugins() {
    return [history()]
  },
  addKeyboardShortcuts() {
    return {
      'Mod-z': () => undo(this.editor.state, this.editor.view.dispatch),
      'Shift-Mod-z': () => redo(this.editor.state, this.editor.view.dispatch),
      'Mod-y': () => redo(this.editor.state, this.editor.view.dispatch),
    }
  },
})

function paragraphsFromText(text) {
  const lines = String(text == null ? '' : text).replace(/\r\n/g, '\n').replace(/\r/g, '\n').split('\n')
  return lines.map((line) => ({
    type: 'paragraph',
    content: line ? [{ type: 'text', text: line }] : [],
  }))
}

function cleanAttrAlign(value) {
  return value === 'left' || value === 'center' || value === 'right' ? value : null
}

function modelToTiptap(model) {
  const nRows = Math.max(1, Number(model.n_rows) || 0)
  const nCols = Math.max(1, Number(model.n_cols) || 0)
  const headerRows = Math.max(0, Number(model.header_rows) || 0)
  const columns = Array.isArray(model.columns) ? model.columns : []
  const byAnchor = new Map()
  const coveredCells = new Set()
  for (const cell of (model.cells || [])) {
    const er = Number(cell.row) + ':' + Number(cell.col)
    byAnchor.set(er, cell)
    for (let rr = Number(cell.row); rr < Number(cell.row) + Math.max(1, Number(cell.row_span) || 1); rr++) {
      for (let cc = Number(cell.col); cc < Number(cell.col) + Math.max(1, Number(cell.col_span) || 1); cc++) {
        coveredCells.add(rr + ':' + cc)
      }
    }
  }
  const rows = []
  for (let r = 0; r < nRows; r++) {
    const rowCells = []
    for (let c = 0; c < nCols; c++) {
      const cell = byAnchor.get(r + ':' + c)
      if (!cell) continue
      const isHeader = r < headerRows
      const kind = cell.kind || 'inline'
      const readonly = kind === 'blocks' || kind === 'raw'
      let displayText = String(cell.text == null ? '' : cell.text)
      if (kind === 'raw' && cell.raw != null) displayText = String(cell.raw)
      const colIndex = Math.min(columns.length - 1, Number(cell.col) || 0)
      const align = columns[colIndex] ? cleanAttrAlign(columns[colIndex].align) : null
      const attrs = {
        colspan: Math.max(1, Number(cell.col_span) || 1),
        rowspan: Math.max(1, Number(cell.row_span) || 1),
        align,
        nm_kind: kind,
        nm_blocks: kind === 'blocks' && Array.isArray(cell.blocks) ? cell.blocks.slice() : null,
        nm_raw: kind === 'raw' ? (cell.raw != null ? String(cell.raw) : String(cell.text || '')) : null,
        nm_readonly: readonly,
      }
      rowCells.push({
        type: isHeader ? 'tableHeader' : 'tableCell',
        attrs,
        content: paragraphsFromText(displayText),
      })
    }
    if (rowCells.length === 0 && !coveredCells.has(r + ':0')) {
      rowCells.push({ type: 'tableCell', attrs: { colspan: 1, rowspan: 1, align: null }, content: paragraphsFromText('') })
    }
    rows.push({ type: 'tableRow', content: rowCells })
  }
  return {
    type: 'doc',
    content: [{ type: 'table', content: rows }],
  }
}

function nodeText(node) {
  if (!node) return ''
  if (node.type === 'text') return node.text || ''
  if (node.type === 'hardBreak') return '\n'
  let out = ''
  for (const child of (node.content || [])) out += nodeText(child)
  return out
}

function cellTextFromNode(node) {
  const blocks = Array.isArray(node.content) ? node.content : []
  if (!blocks.length) return ''
  return blocks.map((block) => nodeText(block)).join('\n')
}

function tiptapToModel(editor, baseModel) {
  const json = editor.getJSON()
  const top = Array.isArray(json.content) ? json.content : []
  const tableNode = top.find((node) => node.type === 'table') || top[0]
  const rowNodes = tableNode && Array.isArray(tableNode.content) ? tableNode.content : []
  const occupied = new Set()
  const cells = []
  const rowAllHeader = []
  const nRows = rowNodes.length
  for (let r = 0; r < nRows; r++) {
    const rowNode = rowNodes[r]
    let c = 0
    let hasCell = false
    let allHeader = true
    for (const cellNode of (rowNode.content || [])) {
      while (occupied.has(r + ':' + c)) c += 1
      const attrs = cellNode.attrs || {}
      const rs = Math.max(1, Number(attrs.rowspan) || 1)
      const cs = Math.max(1, Number(attrs.colspan) || 1)
      const kind = attrs.nm_kind === 'blocks' || attrs.nm_kind === 'raw' ? attrs.nm_kind : 'inline'
      const isHeader = cellNode.type === 'tableHeader'
      if (!isHeader) allHeader = false
      hasCell = true
      const text = kind === 'raw'
        ? String(attrs.nm_raw != null ? attrs.nm_raw : cellTextFromNode(cellNode))
        : cellTextFromNode(cellNode)
      const cell = {
        row: r,
        col: c,
        row_span: rs,
        col_span: cs,
        kind,
        text,
      }
      if (kind === 'blocks') {
        cell.blocks = Array.isArray(attrs.nm_blocks) ? attrs.nm_blocks.slice() : [text]
      }
      if (kind === 'raw') {
        cell.raw = attrs.nm_raw != null ? String(attrs.nm_raw) : text
      }
      cell._align = cleanAttrAlign(attrs.align)
      cells.push(cell)
      for (let rr = r; rr < Math.min(nRows, r + rs); rr++) {
        for (let cc = c; cc < c + cs; cc++) occupied.add(rr + ':' + cc)
      }
      c += cs
    }
    rowAllHeader.push(hasCell && allHeader)
  }
  let nCols = 0
  for (const cell of cells) nCols = Math.max(nCols, cell.col + cell.col_span)
  nCols = Math.max(1, nCols)
  for (let r = 0; r < Math.max(1, nRows); r++) {
    for (let c = 0; c < nCols; c++) {
      if (!occupied.has(r + ':' + c)) {
        cells.push({
          row: r, col: c, row_span: 1, col_span: 1,
          kind: 'inline', text: '', _align: null,
        })
      }
    }
  }
  let headerRows = 0
  for (let r = 0; r < rowAllHeader.length; r++) {
    if (rowAllHeader[r]) headerRows += 1
    else break
  }
  const columns = []
  for (let c = 0; c < nCols; c++) {
    let align = 'default'
    for (const cell of cells) {
      if (cell._align && cell.col <= c && c < cell.col + cell.col_span) {
        align = cell._align
        break
      }
    }
    columns.push({ align, width: null })
  }
  cells.sort((a, b) => (a.row - b.row) || (a.col - b.col))
  for (const cell of cells) delete cell._align
  return {
    format: baseModel.format,
    source: baseModel.source || { start_line: 0, end_line: 0, indent: 0, original: '' },
    n_rows: Math.max(1, nRows),
    n_cols: nCols,
    header_rows: headerRows,
    columns,
    cells,
    caption: baseModel.caption == null ? null : baseModel.caption,
    issues: [],
  }
}

function isReadonlyTarget(container, target) {
  let el = target
  if (el && el.nodeType !== 1) el = el.parentElement
  if (!el || !el.closest) return null
  const cell = el.closest('[data-nm-readonly="true"]')
  if (cell && container.contains(cell)) return cell
  return null
}

function firstTableSelection(editor) {
  let tablePos = null
  editor.state.doc.descendants((node, pos) => {
    if (tablePos === null && node.type.name === 'table') {
      tablePos = pos
      return false
    }
    return true
  })
  if (tablePos === null) return null
  let firstCellPos = null
  editor.state.doc.nodeAt(tablePos).descendants((node, pos) => {
    if (firstCellPos === null && (node.type.name === 'tableCell' || node.type.name === 'tableHeader')) {
      firstCellPos = tablePos + 1 + pos
      return false
    }
    return true
  })
  return firstCellPos
}

function firstRowIsHeader(editor) {
  const json = editor.getJSON()
  const table = (json.content || []).find((node) => node.type === 'table')
  const row = table && table.content && table.content[0]
  if (!row || !row.content || !row.content.length) return false
  return row.content.every((cell) => cell.type === 'tableHeader')
}

function currentCellPos(editor) {
  try {
    const rect = selectedRect(editor.state)
    const index = rect.top * rect.map.width + rect.left
    return rect.map.map[index]
  } catch (e) {
    return null
  }
}

function neighborCellPos(editor) {
  try {
    const rect = selectedRect(editor.state)
    const map = rect.map
    const r = rect.top
    const c = rect.left
    const selfPos = map.map[r * map.width + c]
    if (c + 1 < map.width) {
      const right = map.map[r * map.width + c + 1]
      if (right !== selfPos) return right
    }
    if (r + 1 < map.height) {
      const below = map.map[(r + 1) * map.width + c]
      if (below !== selfPos) return below
    }
    return null
  } catch (e) {
    return null
  }
}

function tableStart(editor) {
  try {
    const rect = selectedRect(editor.state)
    return { start: rect.tableStart, map: rect.map }
  } catch (e) {
    return null
  }
}

function setCurrentColumnAlign(editor, value) {
  if (!editor || !editor.state) return false
  try {
    const rect = selectedRect(editor.state)
    const table = rect.table
    const map = rect.map
    const left = rect.left
    const right = rect.right
    const tr = editor.state.tr
    const seen = new Set()
    for (let r = 0; r < map.height; r++) {
      for (let c = left; c < right; c++) {
        const relPos = map.map[r * map.width + c]
        if (seen.has(relPos)) continue
        seen.add(relPos)
        const node = table.nodeAt(relPos)
        if (!node || (node.type.name !== 'tableCell' && node.type.name !== 'tableHeader')) continue
        tr.setNodeMarkup(rect.tableStart + relPos, null, Object.assign({}, node.attrs, { align: value }))
      }
    }
    editor.view.dispatch(tr)
    editor.view.focus()
    return true
  } catch (e) {
    return false
  }
}

function tableDimensions(editor) {
  let info = null
  editor.state.doc.descendants((node) => {
    if (info === null && node.type.name === 'table') {
      const map = TableMap.get(node)
      info = { rows: map.height, cols: map.width }
      return false
    }
    return true
  })
  return info || { rows: 0, cols: 0 }
}

function currentRowIndex(editor) {
  try {
    return selectedRect(editor.state).top
  } catch (e) {
    return -1
  }
}

function ensureMergeSelection(editor) {
  const state = editor.state
  if (state.selection instanceof CellSelection) return true
  try {
    const rect = selectedRect(state)
    const map = rect.map
    const r = rect.top
    const c = rect.left
    const selfPos = map.map[r * map.width + c]
    let targetPos = null
    if (c + 1 < map.width) {
      const right = map.map[r * map.width + c + 1]
      if (right !== selfPos) targetPos = right
    }
    if (targetPos === null && r + 1 < map.height) {
      const below = map.map[(r + 1) * map.width + c]
      if (below !== selfPos) targetPos = below
    }
    if (targetPos === null) return false
    const anchor = rect.tableStart + selfPos
    const head = rect.tableStart + targetPos
    editor.view.dispatch(state.tr.setSelection(CellSelection.create(state.doc, anchor, head)))
    return true
  } catch (e) {
    return false
  }
}

function setFirstRowHeader(editor, on) {
  if (!editor || firstRowIsHeader(editor) === !!on) return true
  const cellPos = firstTableSelection(editor)
  if (cellPos == null) return false
  try {
    editor.chain().focus().setTextSelection(cellPos + 1).toggleHeaderRow().run()
    return true
  } catch (e) {
    return false
  }
}

function mount(container, options) {
  const model = options && options.model ? options.model : {
    format: 'markdown', n_rows: 2, n_cols: 2, header_rows: 1,
    columns: [], cells: [], source: {}, caption: null, issues: [],
  }
  const capabilities = (options && options.capabilities) || {}
  const editor = new Editor({
    element: container,
    extensions: [
      Document,
      Paragraph,
      Text,
      Table.configure({ resizable: false }),
      TableRow,
      NmTableCell,
      NmTableHeader,
      NmHistory,
    ],
    content: modelToTiptap(model),
    editable: true,
    editorProps: {
      attributes: {
        class: 'nm-table-rich-content',
        spellcheck: 'false',
      },
    },
  })

  const block = (event) => {
    if (!isReadonlyTarget(container, event.target)) return
    if (event.type === 'beforeinput' || event.type === 'paste' || event.type === 'cut' || event.type === 'drop') {
      event.preventDefault()
      event.stopPropagation()
    }
  }
  const blockKey = (event) => {
    if (!isReadonlyTarget(container, event.target)) return
    const key = event.key || ''
    if (key === 'Tab' || key === 'Escape' || key.startsWith('Arrow') || key === 'Home' || key === 'End') return
    if (event.ctrlKey || event.metaKey || event.altKey) return
    event.preventDefault()
    event.stopPropagation()
  }
  container.addEventListener('beforeinput', block, true)
  container.addEventListener('paste', block, true)
  container.addEventListener('cut', block, true)
  container.addEventListener('drop', block, true)
  container.addEventListener('keydown', blockKey, true)

  const controller = {
    capabilities,
    getDocument() {
      return tiptapToModel(editor, model)
    },
    focus() {
      try { editor.commands.focus() } catch (e) {}
    },
    destroy() {
      container.removeEventListener('beforeinput', block, true)
      container.removeEventListener('paste', block, true)
      container.removeEventListener('cut', block, true)
      container.removeEventListener('drop', block, true)
      container.removeEventListener('keydown', blockKey, true)
      try { editor.destroy() } catch (e) {}
      container.innerHTML = ''
    },
    addRowAbove() { try { return !!editor.chain().focus().addRowBefore().run() } catch (e) { return false } },
    addRowBelow() { try { return !!editor.chain().focus().addRowAfter().run() } catch (e) { return false } },
    deleteRow() {
      const dim = tableDimensions(editor)
      if (dim.rows <= 1) return { ok: false, reason: 'last_row', message: '表格至少保留一行' }
      if (model.format === 'markdown' && currentRowIndex(editor) <= 0) {
        return { ok: false, reason: 'header_row', message: 'Markdown 表格不能删除表头行' }
      }
      try {
        const ok = !!editor.chain().focus().deleteRow().run()
        return ok ? { ok: true } : { ok: false, message: '删除行失败' }
      } catch (e) {
        return { ok: false, message: '删除行失败' }
      }
    },
    addColumnLeft() { try { return !!editor.chain().focus().addColumnBefore().run() } catch (e) { return false } },
    addColumnRight() { try { return !!editor.chain().focus().addColumnAfter().run() } catch (e) { return false } },
    deleteColumn() {
      const dim = tableDimensions(editor)
      if (dim.cols <= 1) return { ok: false, reason: 'last_col', message: '表格至少保留一列' }
      try {
        const ok = !!editor.chain().focus().deleteColumn().run()
        return ok ? { ok: true } : { ok: false, message: '删除列失败' }
      } catch (e) {
        return { ok: false, message: '删除列失败' }
      }
    },
    mergeCells() {
      if (!capabilities.spans) return false
      if (!ensureMergeSelection(editor)) return false
      try { return !!editor.chain().focus().mergeCells().run() } catch (e) { return false }
    },
    splitCell() {
      if (!capabilities.spans) return false
      try { return !!editor.chain().focus().splitCell().run() } catch (e) { return false }
    },
    setAlign(value) { return setCurrentColumnAlign(editor, value) },
    setHeaderRow(on) { return setFirstRowHeader(editor, on) },
    firstRowIsHeader() { return firstRowIsHeader(editor) },
    undo() { try { undo(editor.state, editor.view.dispatch); editor.view.focus() } catch (e) {} },
    redo() { try { redo(editor.state, editor.view.dispatch); editor.view.focus() } catch (e) {} },
    _editor: editor,
  }
  return controller
}

const NmTableRich = { mount }
if (typeof window !== 'undefined') {
  window.NmTableRich = NmTableRich
}

export { NmTableRich }
export default NmTableRich
