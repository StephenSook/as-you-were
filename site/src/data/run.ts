// One run as the pages read it. scripts/build-run.ts makes it from a run folder.
export type Kind = 'recorded' | 'live' | 'played card' | 'planted crash'
export type Step = 'panic' | 'second_linux' | 'machine_runs' | 'full_server' | 'protected' | 'kernel_changed'

export const steps: readonly Step[] = ['panic', 'second_linux', 'machine_runs', 'full_server', 'protected', 'kernel_changed']
export const kinds: readonly Kind[] = ['recorded', 'live', 'played card', 'planted crash']

export type RunEvent = {
  t_ms: number
  // 0 is the caller, outside all servers.
  server: number
  step: Step
  count: number | null
  text: string
  file: string
  line: number
  kind: Kind
}

export type Run = {
  id: string
  commit: string
  date_utc: string
  servers: number
  real: boolean
  virtax: boolean
  clock: 'caller'
  pause_ms: number
  events: RunEvent[]
  // [t_ms, count] as the caller saw it. No row where it saw nothing.
  samples: [number, number][]
  // For each sample the line of count.csv that holds it.
  sample_lines: number[]
  // True for the made-up fixture. Such a page says so and is never published.
  sample: boolean
}

// A run that had to fail, and failed: the same crash without the part that is tested. It is never shown as a run.
export type Control = Omit<Run, 'pause_ms'> & {
  role: 'control'
  verdict: 'FAIL'
  // From the last answer before the crash to the next one, or to the end of the recording. `back` is that next count.
  silence: { from: number; to: number; ms: number; back: number | null }
}
export type Controls = Record<string, Control>

// One measured fact, as results/facts.json holds it. A control is a run that must fail to mean anything.
export type Fact = {
  value: number
  unit: string
  n: number
  worst: number | null
  commit: string
  run: string
  // "<path in the repository>:<line>"
  source_line: string
  must_fail?: boolean
  sample?: boolean
}
export type Facts = Record<string, Fact>

// Each caller asks at its own pace. A longer time than this between two answers is a silence.
export function silenceOver(samples: Run['samples']): number {
  const gaps = samples.slice(1).map(([t], i) => t - samples[i]![0]).sort((a, b) => a - b)
  return Math.max(150, 2.5 * (gaps[Math.floor(gaps.length / 2)] ?? 0))
}

export async function loadRun(id: string): Promise<Run> {
  if (!/^[a-z0-9][a-z0-9-]*$/i.test(id)) throw new Error(`not a run id: ${id}`)
  const answer = await fetch(`${import.meta.env.BASE_URL}data/${id}.json`)
  if (!answer.ok) throw new Error(`run ${id}: ${answer.status}`)
  return (await answer.json()) as Run
}
