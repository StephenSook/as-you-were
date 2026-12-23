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

export async function loadRun(id: string): Promise<Run> {
  if (!/^[a-z0-9][a-z0-9-]*$/i.test(id)) throw new Error(`not a run id: ${id}`)
  const answer = await fetch(`${import.meta.env.BASE_URL}data/${id}.json`)
  if (!answer.ok) throw new Error(`run ${id}: ${answer.status}`)
  return (await answer.json()) as Run
}
