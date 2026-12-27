import { basename, dirname } from 'node:path'
import type { Recovery } from '../src/data/run.ts'
import { type Comeback, Refused, whole } from './rounds.ts'

const order: Recovery['step'][] = ['stop', 'linux', 'told', 'drives', 'storage', 'network', 'goes', 'answer']

// The table gives the intervals in order. Its FACT lines name the steps and the round they belong to.
export function recoveryOf(lines: string[], name: string, commit: string | null, [from, to]: [number, number]): Recovery[] {
  const round = basename(name)
  const fault = (why: string) => new Refused(`two-seconds.txt for ${round}: ${why}`)
  const [unit, ...rounds] = lines[0]?.trim().split(/\s+/) ?? []
  const column = rounds.indexOf(round)
  if (unit !== 'ms' || column < 0 || rounds.lastIndexOf(round) !== column) throw fault('missing or repeated column')
  const cell = (line: number, label: string): string => {
    const [row, ...values] = lines[line]?.trim().split(/\s{2,}/) ?? []
    if (row !== label || values.length !== rounds.length) throw fault(`missing or incomplete row for ${label}`)
    return values[column]!
  }
  const pause = to - from
  const total = cell(order.length + 1, 'together, the silence that the judges found')
  if (total !== String(pause) && total !== pause.toLocaleString('en-US')) throw fault(`the caller's silence was ${pause} ms, the table says ${total}`)

  const facts = lines.filter((line) => line.startsWith('FACT ')).map((line) => {
    try {
      return JSON.parse(line.slice('FACT '.length)) as Record<string, unknown>
    } catch {
      throw fault('unreadable FACT line')
    }
  })
  let end_ms = from
  const parts = order.map((step, i) => {
    const id = `${dirname(name)}-${round}-within-${step}`
    const [fact, other] = facts.filter((one) => one?.id === id)
    if (!fact || other || fact.commit !== commit || fact.n !== 1) throw fault(`expected one ${id} from this build`)
    const { value, worst, unit } = fact
    const edge = step === 'stop' || step === 'answer'
    if (!whole(value) || (edge ? !whole(worst) : worst !== null) || typeof unit !== 'string' || !unit.startsWith('ms ')) {
      throw fault(`invalid duration for ${step}`)
    }
    const max_ms = whole(worst) ? worst : value
    const label = unit.slice(3).split(',')[0]!
    if (max_ms < value || max_ms === 0 || cell(i + 1, label) !== (edge ? `${value} to ${max_ms}` : String(value))) {
      throw fault(`the table and ${id} must give the same valid duration`)
    }
    // Both clocks agree on the length of the silence. Only the offset between them is unknown.
    // Draw halfway between its limits, keeping both readings for anyone inspecting the strip.
    end_ms += (value + max_ms) / 2
    return { step, min_ms: value, max_ms, end_ms }
  })
  // A later stop leaves less time for the answer. Both extremes must fit, even if their average does.
  const first = parts[0]!
  const last = parts.at(-1)!
  const middle = parts.slice(1, -1).reduce((sum, part) => sum + part.min_ms, 0)
  if (first.min_ms + middle + last.max_ms !== pause || first.max_ms + middle + last.min_ms !== pause) {
    throw fault(`the parts do not add up to the silence of ${pause} ms`)
  }
  return parts
}

// The same for a series without such a table, from the round alone. The server wrote down how long after the stop of the other processors
// each step was done, and the judges say how long the caller heard nothing. What is left is before the stop and after the machine went on.
// Nothing here says how much of it is which, so each of the two is given as anything from none of it to all of it.
export function recoveryIn({ steps }: Comeback, [from, to]: [number, number]): Recovery[] {
  const done = [steps.linux, steps.told, steps.drives, steps.storage, steps.network, steps.goes]
  const left = to - from - steps.goes
  if (left < 0) throw new Refused(`the machine went on ${steps.goes} ms after the stop, and the caller heard nothing for ${to - from} ms alone`)
  let end_ms = from + left / 2
  const between = order.slice(1, -1).map((step, i): Recovery => {
    const ms = done[i]! - (done[i - 1] ?? 0)
    end_ms += ms
    return { step, min_ms: ms, max_ms: ms, end_ms }
  })
  return [{ step: 'stop', min_ms: 0, max_ms: left, end_ms: from + left / 2 }, ...between, { step: 'answer', min_ms: 0, max_ms: left, end_ms: to }]
}
