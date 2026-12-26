// Loads the recording and counts it beside the page, so that the page goes on drawing. The first count keeps the texts, and
// each later one counts them again with one line changed or as they are. Nothing is loaded twice.
import { count, type Edit, type Progress, type Recording, type Result, type Side } from './counter.ts'
import known from './recording.json'

export type Request = { folder: string } | { edit?: Edit }
export type Reply = { problem: string } | { step: Progress } | { result: Result; hashes: Recording }

const send = (reply: Reply): void => postMessage(reply)
let original: { data: Recording; hashes: Recording; ends: Record<Side, number> } | undefined

async function load(folder: string, name: string): Promise<ArrayBuffer> {
  const answer = await fetch(new URL(name, folder))
  if (!answer.ok) throw new Error(`${name}: ${answer.status}`)
  const bytes = await answer.arrayBuffer()
  // Some hosts say of such a file that it is packed text, and then the browser has unpacked it already.
  const [first, second] = new Uint8Array(bytes, 0, 2)
  return first === 0x1f && second === 0x8b ? new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer() : bytes
}

const hash = async (bytes: ArrayBuffer): Promise<string> =>
  [...new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))].map((byte) => byte.toString(16).padStart(2, '0')).join('')

self.onmessage = async ({ data: asked }: MessageEvent<Request>) => {
  // What to say when the step that runs now fails.
  let problem = 'The browser could not read the recording.'
  try {
    if ('folder' in asked) {
      const [data, hashes] = [{} as Recording, {} as Recording]
      for (const name of ['panics', 'asks', 'listens'] as const) {
        const bytes = await load(asked.folder, name === 'panics' ? 'panics.txt' : `${name}.txt.gz`)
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
