// One round as the pages read it. scripts/build-run.ts makes it from the raw files in results/.
export type Kind = 'recorded' | 'planted crash'
export type Step = 'panic' | 'second_linux' | 'virtax_runs' | 'machine_runs' | 'full_server' | 'protected' | 'kernel_changed'

export type RunEvent = {
  t_ms: number
  // 0 is the caller, outside all servers.
  server: number
  // The machine that this event tells of, when it is one of several.
  machine?: number
  step: Step
  count: number | null
  text: string
  file: string
  line: number
  kind: Kind
  // The time is that of the order to crash: nobody wrote down when the line of the panic came.
  ordered?: true
}

// A number that somebody counted, and the lines in the repository that hold it, at the commit that holds the file.
export type Counted = { value: number; unit: string; path: string; line: number; to: number; kept: string }

// Words of a page of the repository, and the line that holds them.
export type Said = { text: string; path: string; line: number; kept: string }

type Round = {
  // Where the raw files lie in the repository, and the commit that holds them. Every `file` here is a path in this folder.
  folder: string
  kept: string
  // What the server says about its virtax, and which processor its computer has.
  version: string
  cpu: string
  date_utc: string
  servers: number
  real: boolean
  // The machine whose caller is shown, among the machines of this round that were judged.
  machine: { n: number; of: number }
  // How many machines were on the server, when the judges looked at one of several.
  on_server: { value: number; text: string; file: string; line: number } | null
  events: RunEvent[]
  // [t_ms, count] for each answer that the caller got, and for each of them the line of `answers` that holds it.
  samples: [number, number][]
  sample_lines: number[]
  answers: string
  // When that file is packed in its folder: another folder of the repository, which has it as it was, and the commit that holds that one.
  open?: { folder: string; kept: string }
  // How that file has its times: in ms from the first question on, as they are here, or in ns.
  times: 'ms' | 'ns'
  // What the console of the machine's own server says from the panic on.
  console: { server: number; file: string; lines: { line: number; text: string }[] }
  // How often this was done. Of all machines in all of these rounds, so many went on. And of all writes that were confirmed before the crash, so
  // many were on the disk after it.
  rounds: Counted
  went_on: Counted
  of: Counted
  writes: { kept: Counted; of: Counted } | null
  // True for the made-up fixture. Such a page says so and is never published.
  sample: boolean
}

// The same crash on virtax as its makers publish it. The machine must be lost there, or the run beside it proves nothing.
export type Control = Round & {
  role: 'control'
  // How the caller's connection ended. Either it broke, or it stayed open and nobody answered on it any more, until another start
  // of the machine answered on a new one. And what shows that the machine began anew.
  lost: { t_ms: number; text: string; file: string; line: number; broke: boolean }
  again: { text: string; file: string; line: number }
  // How long it took from the crash until a new connection had an answer, in the round that was the quickest and in the one that
  // was the slowest. Only where every round says that the old connection was lost, and how long that took.
  anew: { least: Run['longest']; most: Run['longest'] } | null
  // Where the plan of the series says that this is the crash beside it, on the same server and with the same caller. Null: it does not.
  same: Said | null
}

// Durations on the server's clock, with the end of each interval placed on the caller's clock.
export type Recovery = {
  step: 'stop' | 'linux' | 'told' | 'drives' | 'storage' | 'network' | 'goes' | 'answer'
  min_ms: number
  max_ms: number
  end_ms: number
}

export type Run = Round & {
  // Of a build of mine from before the one that docs/LIMITS.md calls the 100-round build.
  earlier: boolean
  id: string
  // Three servers share a storage on a fourth one, which does not crash. This is where the repository says so. Null for one server.
  storage: Said | null
  // Where the caller was, when the description of the series says it.
  caller: Said | null
  pause_ms: number
  // [last answer before, first answer after] for each time in which the caller asked and got no answer.
  silences: [number, number][]
  // The longest of them, `pause_ms`, ends with an answer. How long the caller waited for the one after that, when that was a silence too.
  then_ms: number | null
  recovery?: Recovery[]
  // The longest silence of all machines in all rounds, in ms and in the unit of the row that has it, and the words of that row.
  // With the name of a round it is the wait of a second caller, who asked a third machine of the same server.
  longest: { ms: number; text: string; holds: string; round?: string } & Omit<Counted, 'value' | 'unit'>
  // What that second caller waited in this round.
  third: Run['longest'] | null
  // When it is the first round of a long series.
  loads?: Loads
  plain: Control
}

// A series of which the pages show no film, only the count. Not all servers of its cluster crashed.
type Count = Pick<Round, 'folder' | 'kept' | 'version' | 'servers' | 'real' | 'rounds' | 'went_on' | 'of' | 'writes' | 'sample'> & { among?: number }
export type Tally = Count & Pick<Run, 'id'> & {
  // Null: nobody measured it.
  longest: Run['longest'] | null
  // The series that this one is the same crash as, with another build.
  like?: string
  // When the crashes were played under more than one load.
  loads?: Loads
  // Null: nothing stands beside this series.
  plain: (Count & Pick<Control, 'role' | 'again'>) | null
  // Rounds that were jobs on public computers: whose computers, what the judge says of each lost one and when its last answer came
  // (in seconds after the crash), and how many more ended without a verdict and why. Those are not in the count.
  jobs?: { place: Said; lost: (Said & { after: string; alive: boolean })[]; cause: Said | null; unjudged: Counted & { why: (Said & { times: number })[] } }
}

// A long series of one crash under several loads: how each load went, how long every caller waited, and what such a count can show.
export type Loads = {
  // `words` are those of the README of the series. Each wait has the name of its round and is in ms.
  each: { name: string; words: Said; went_on: Counted; of: Counted; waits: [string, number][] }[]
  shortest: Counted
  longest: Counted
  // In so many rounds the caller waited for more than 3 s, and what the README says of the machine in them.
  over: Counted
  same: Said
  // The least share in percent that the count can show, and with which certainty.
  least: Counted
  sure: Said
  plan: Said
}

// What psql was asked and what it printed while the server crashed: some lines of the file that has it, word for word. Each one
// belongs to a moment, so that two sides can stand beside one another.
export type Side = Pick<Round, 'folder' | 'kept' | 'version' | 'real' | 'went_on' | 'of' | 'sample'> & {
  file: string
  lines: { line: number; t: string; text: string; part: 'begin' | 'before' | 'panic' | 'after' | 'end' }[]
  // The process and the transaction, as Postgres names them in each answer.
  names: string[]
}
export type Session = Side & { id: string; plain: Side }

// Crashes of a server with a Kubernetes in its machines: after so many of all the open sessions of its users went on, and after so
// many it saw no change of a node or a pod.
type Watch = Pick<Round, 'folder' | 'kept' | 'version' | 'went_on' | 'of' | 'sample'> & { unchanged: Counted }
export type Watched = Watch & { id: string; plain: Watch }

export type Series = Run | Tally | Session | Watched

export const isSession = (one: Series): one is Session => 'lines' in one
export const isWatched = (one: Series): one is Watched => 'unchanged' in one
export const isRun = (one: Series): one is Run => 'samples' in one
// Such a series can have a film too, of its first round.
export type Long = (Run | Tally) & { loads: Loads }
export const isLong = (one: Series): one is Long => 'loads' in one
// The series of which the pages have a row in the table.
export const isCounted = (one: Series): one is Run | Tally => !isSession(one) && !isWatched(one)

export async function loadRun(id: string): Promise<Run> {
  if (!/^[a-z0-9][a-z0-9-]*$/i.test(id)) throw new Error(`not a run id: ${id}`)
  const answer = await fetch(`${import.meta.env.BASE_URL}data/${id}.json`)
  if (!answer.ok) throw new Error(`run ${id}: ${answer.status}`)
  const run = (await answer.json()) as Series
  if (!isRun(run)) throw new Error(`${id} has no film`)
  return run
}
