// The recording of the hundred crashes as the page gets it, unpacked. tests/recording.setup.ts made it.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { gunzipSync } from 'node:zlib'
import type { Recording } from '../src/count/counter.ts'

export const packed = (name: string): Buffer => readFileSync(join(import.meta.dirname, '..', 'public', 'hundred', name))
export const recording = (): Recording => ({
  asks: gunzipSync(packed('asks.txt.gz')).toString(),
  listens: gunzipSync(packed('listens.txt.gz')).toString(),
  panics: packed('panics.txt').toString(),
})
