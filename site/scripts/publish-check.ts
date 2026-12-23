// Stops a publish of the made-up sample. Run it on the built folder before anything goes to a public address.
import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'

function files(dir: string, ends: string, under = ''): string[] {
  if (!existsSync(join(dir, under))) return []
  return readdirSync(join(dir, under), { withFileTypes: true }).flatMap((entry) => {
    const path = under ? `${under}/${entry.name}` : entry.name
    if (entry.isDirectory()) return files(dir, ends, path)
    return entry.name.endsWith(ends) ? [path] : []
  })
}

export function faults(dir: string): { faults: string[]; runs: number; pages: number } {
  const found: string[] = []
  const runs = files(join(dir, 'data'), '.json')
  const pages = files(dir, '.html')
  if (runs.length === 0) found.push('no run file in data/')
  if (pages.length === 0) found.push('no page')
  for (const name of runs) {
    const run = JSON.parse(readFileSync(join(dir, 'data', name), 'utf8')) as { sample?: unknown }
    if (run.sample !== false) found.push(`data/${name} is sample data`)
  }
  for (const name of pages) {
    if (/data-sample|sample-flag/.test(readFileSync(join(dir, name), 'utf8'))) found.push(`${name} was built from sample data`)
  }
  return { faults: found, runs: runs.length, pages: pages.length }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const dir = process.argv[2] ?? join(import.meta.dirname, '..', 'dist')
  const result = faults(dir)
  for (const fault of result.faults) console.error(`not for publishing: ${fault}`)
  console.log(`publish check: ${result.runs} run file(s), ${result.pages} page(s), ${result.faults.length} fault(s)`)
  process.exit(result.faults.length > 0 ? 1 : 0)
}
