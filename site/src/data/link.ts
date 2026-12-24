// A link to the line, or the lines, of a file of the repository, at the commit that holds it.
import type { Control, Counted, Run } from './run.ts'

export const escape = (text: string): string =>
  text.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]!)

export const lineOf = (repo: string, round: Pick<Run | Control, 'kept' | 'folder'>, file: string, line: number): string =>
  escape(`${repo}/blob/${round.kept}/${round.folder}/${file}#L${line}`)

export const linesOf = (repo: string, { kept, path, line, to = line }: Pick<Counted, 'kept' | 'path' | 'line'> & { to?: number }): string =>
  escape(`${repo}/blob/${kept}/${path}#L${line}${to > line ? `-L${to}` : ''}`)
