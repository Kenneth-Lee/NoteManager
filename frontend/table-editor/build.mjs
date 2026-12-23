import { build } from 'esbuild'
import { fileURLToPath } from 'node:url'
import path from 'node:path'

const here = path.dirname(fileURLToPath(import.meta.url))
const root = path.resolve(here, '..', '..')
const outfile = path.join(root, 'notemanager', 'renderer', 'assets', 'nm-table-rich.js')

await build({
  entryPoints: [path.join(here, 'src', 'index.js')],
  outfile,
  bundle: true,
  format: 'iife',
  globalName: 'NmTableRichBundle',
  minify: true,
  legalComments: 'inline',
  target: ['es2020'],
  banner: {
    js: '/* Bundled table editor: Tiptap / ProseMirror, MIT licensed. Source: frontend/table-editor. */',
  },
})

console.log(`built ${outfile}`)
