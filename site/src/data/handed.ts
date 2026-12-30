// The build that is handed in. The pages play no crash of it, so what they say of it comes from the facts of its two rows and from the
// README, which has its two ids. When one of them says something else than the words of the pages, the build stops.
type Fact = { value: number; n: number; commit: string; source_line: string }
type Share = { value: number; n: number; href: string }

export type HandedIn = {
  // Its commit in the lab, as the results name it, and the public one with the same tree.
  lab: string
  twin: string
  // Rounds of two crashes in a row, and crashes in other ways.
  rounds: Share
  ways: Share
  // What a third count says of the hundred crashes of an earlier build.
  hundred: { went: number; open: number; href: string }
}

export function handedIn(facts: Record<string, Fact>, readme: string, at: (path: string) => string): HandedIn {
  const own = facts['rented-11-rounds-held']
  const ways = Object.entries(facts).filter(([id]) => /^rented-12-[a-z]+-held$/.test(id)).map(([, fact]) => fact)
  const ids = /lab ids: `([0-9a-f]{12})` = `([0-9a-f]{12})` and /.exec(readme)
  const third = /with a restart before each crash: the machine went on after \[100 of 100\].* My \[third count\]\(([^)]+)\) of the same rounds says so of (\d+) and leaves (\d+) undecided\./.exec(readme)
  if (!own || !ids || !third) throw new Error('results/facts.json or README.md does not say how the build that is handed in did')
  if (![own, ...ways].every(({ commit }) => commit.startsWith(ids[1]!))) throw new Error(`the README names ${ids[1]} as the build that is handed in, and the facts name another one`)
  if (own.n !== 10 || ways.length !== 5 || ways.some(({ n }) => n !== 5)) throw new Error('the pages say ten rounds, and five other ways with five crashes each')
  const [file, line] = own.source_line.split(':') as [string, string]
  const [page, part] = third[1]!.split('#') as [string, string]
  return {
    lab: ids[1]!,
    twin: ids[2]!,
    rounds: { value: own.value, n: own.n, href: `${at(file)}#L${line}` },
    ways: { value: ways.reduce((sum, { value }) => sum + value, 0), n: 25, href: at('results/rented-12/README.md') },
    hundred: { went: Number(third[2]), open: Number(third[3]), href: `${at(page)}#${part}` },
  }
}
