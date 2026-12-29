// Loads the recording and counts it beside the page, so that the page goes on drawing. The first count keeps the texts, and
// each later one counts them again with one line changed or as they are. Nothing is loaded twice.
import { count, type Edit, type Progress, type Recording, type Result, type Side } from './counter.ts'
import known from './recording.json' with { type: 'json' }

export type Request = { folder: string } | { edit?: Edit }
type Loading = { received: number; total?: number }
export type Reply = { problem: string } | { loading: Loading } | { step: Progress } | { result: Result; hashes: Recording }

const send = (reply: Reply): void => postMessage(reply)
let original: { data: Recording; hashes: Recording; ends: Record<Side, number> } | undefined

type Download = { received: number; allSized: boolean; last: number }

async function load(folder: string, file: keyof Recording, progress: Download): Promise<ArrayBuffer> {
  const name = file === 'panics' ? 'panics.txt' : `${file}.txt.gz`
  const answer = await fetch(new URL(name, folder))
  if (!answer.ok || !answer.body) throw new Error(`${name}: ${answer.status}`)

  // Content-Length counts packed bytes when the browser unpacks the response on the way.
  const encoding = answer.headers.get('Content-Encoding')?.toLowerCase()
  const length = answer.headers.get('Content-Length') ?? ''
  const expected = progress.received + Number(length)
  if ((encoding && encoding !== 'identity') || !/^\d+$/.test(length) || !Number.isSafeInteger(expected)) progress.allSized = false

  const reader = answer.body.getReader()
  const pieces: Uint8Array<ArrayBuffer>[] = []
  let reported: Loading | undefined
  for (;;) {
    const { done, value } = await reader.read()
    if (!done) {
      pieces.push(value)
      progress.received += value.byteLength
    }
    const { received } = progress
    if (received > expected || (done && received !== expected)) progress.allSized = false
    const now = performance.now()
    if (done || now - progress.last >= 100) {
      // Only the last response can tell us the size of the whole recording.
      const loading: Loading = { received }
      if (file === 'listens' && progress.allSized) loading.total = expected
      if (reported?.received !== received || reported.total !== loading.total) send({ loading })
      progress.last = now
      reported = loading
    }
    if (done) break
  }
  const body = new Blob(pieces)
  // Some hosts say of such a file that it is packed text, and then the browser has unpacked it already.
  const [first, second] = new Uint8Array(await body.slice(0, 2).arrayBuffer(), 0, 2)
  return first === 0x1f && second === 0x8b ? new Response(body.stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer() : body.arrayBuffer()
}

const hash = async (bytes: ArrayBuffer): Promise<string> =>
  [...new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))].map((byte) => byte.toString(16).padStart(2, '0')).join('')

self.onmessage = async ({ data: asked }: MessageEvent<Request>) => {
  // What to say when the step that runs now fails.
  let problem = 'The browser could not read the recording.'
  try {
    if ('folder' in asked) {
      const [data, hashes] = [{} as Recording, {} as Recording]
      const progress = { received: 0, allSized: true, last: performance.now() }
      for (const name of ['panics', 'asks', 'listens'] as const) {
        const bytes = await load(asked.folder, name, progress)
        hashes[name] = await hash(bytes)
        data[name] = new TextDecoder().decode(bytes)
      }
      problem = 'The recording differs from the files in the repository.'
      for (const name of ['asks', 'listens', 'panics'] as const) if (hashes[name] !== known[name]) throw new Error(`${name}: ${hashes[name]}`)
      problem = 'The browser could not finish the count.'
      const result = count(data, (step) => send({ step }))
      original = { data, hashes, ends: { asks: result.asks.last, listens: result.listens.last } }
      send({ result, hashes })
    } else {
      problem = 'The browser could not finish the count.'
      const { data, hashes, ends } = original!
      send({ result: count(data, undefined, asked.edit && { edit: asked.edit, ends }), hashes })
    }
  } catch (error) {
    console.error(error)
    send({ problem })
  }
}
