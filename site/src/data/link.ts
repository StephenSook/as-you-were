// A link to the line, or the lines, of a file of the repository, at the commit that holds it.
import type { Counted, Run, Tally } from './run.ts'

export const escape = (text: string): string =>
  text.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]!)

// No link leads into an archive. The file of a round that lies in one is open in another folder, under its own name.
export function lineOf(repo: string, round: Pick<Tally, 'kept' | 'folder'> & Partial<Pick<Run, 'answers' | 'open'>>, file: string, line: number): string {
  const [{ kept, folder }, name] = round.open && file === round.answers ? [round.open, file.split('/').at(-1)!] : [round, file]
  return escape(`${repo}/blob/${kept}/${folder}/${name}#L${line}`)
}

export const linesOf = (repo: string, { kept, path, line, to = line }: Pick<Counted, 'kept' | 'path' | 'line'> & { to?: number }): string =>
  escape(`${repo}/blob/${kept}/${path}#L${line}${to > line ? `-L${to}` : ''}`)
