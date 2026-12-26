// Stops a publish of the made-up sample, of a page that names the address of a computer, and of another recording than the one that the page counts. Run it on the built folder before anything goes to a public address.
import { createHash } from 'node:crypto'
import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'
import { gunzipSync } from 'node:zlib'
import recording from '../src/count/recording.json' with { type: 'json' }

function files(dir: string, ends: string, under = ''): string[] {
  if (!existsSync(join(dir, under))) return []
  return readdirSync(join(dir, under), { withFileTypes: true }).flatMap((entry) => {
    const path = under ? `${under}/${entry.name}` : entry.name
    if (entry.isDirectory()) return files(dir, ends, path)
    return entry.name.endsWith(ends) ? [path] : []
  })
}

function marked(value: unknown): boolean {
  if (typeof value !== 'object' || value === null) return false
  return Object.entries(value).some(([key, inner]) => (key === 'sample' && inner === true) || marked(inner))
}

// The address of a computer: no page and no file of a run needs one. The computer's own ones, 127.x and 0.0.0.0, name nobody.
const address = /(?<![\d.])(?!127\.|0\.0\.0\.0)(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\d.]*\d)|(?<![\w:])[23][0-9a-f]{3}:(?:[0-9a-f]{0,4}:){2,6}[0-9a-f]{0,4}(?![\w:])/i

// The SHA-256 of a file as it is unpacked, or why there is none.
function hashOf(file: string): string {
  try {
    const bytes = readFileSync(file)
    return createHash('sha256').update(file.endsWith('.gz') ? gunzipSync(bytes) : bytes).digest('hex')
  } catch (error) {
    return String(error)
  }
}

export function faults(dir: string): { faults: string[]; runs: number; pages: number } {
  const found: string[] = []
  const series = files(join(dir, 'data'), '.json')
  const pages = files(dir, '.html')
  if (pages.length === 0) found.push('no page')
  let runs = 0
  for (const name of series) {
    const data: unknown = JSON.parse(readFileSync(join(dir, 'data', name), 'utf8'))
    // A run says at its top that it is no sample. And no file holds the mark of a sample anywhere, also not in the round beside a run.
    const isRun = typeof data === 'object' && data !== null && 'samples' in data
    if (isRun) runs += 1
    if ((isRun && (data as { sample?: unknown }).sample !== false) || marked(data)) found.push(`data/${name} is sample data`)
  }
  for (const name of [...series.map((one) => `data/${one}`), ...pages]) {
    if (address.test(readFileSync(join(dir, name), 'utf8'))) found.push(`${name} holds the address of a computer`)
  }
  if (runs === 0) found.push('no run file in data/')
  for (const name of pages) {
    if (/data-sample|sample-flag/.test(readFileSync(join(dir, name), 'utf8'))) found.push(`${name} was built from sample data`)
  }
  // The page that counts the hundred crashes stops at any other recording, so it would be there and could not count.
  if (!pages.includes('count/index.html')) found.push('no page count/')
  for (const [name, known] of Object.entries(recording)) {
    const file = `hundred/${name}.txt${name === 'panics' ? '' : '.gz'}`
    if (!existsSync(join(dir, file))) found.push(`${file} is missing`)
    else if (hashOf(join(dir, file)) !== known) found.push(`${file} is not the recording that src/count/recording.json names`)
  }
  return { faults: found, runs, pages: pages.length }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const dir = process.argv[2] ?? join(import.meta.dirname, '..', 'dist')
  const result = faults(dir)
  for (const fault of result.faults) console.error(`not for publishing: ${fault}`)
  console.log(`publish check: ${result.runs} run file(s), ${result.pages} page(s), ${result.faults.length} fault(s)`)
  process.exit(result.faults.length > 0 ? 1 : 0)
}
