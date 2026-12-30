// The build that is handed in. The pages play no crash of it, so what they say of it comes from the facts of its three rows and from the
// README, which has its two ids. When one of them says something else than the words of the pages, the build stops.
type Fact = { value: number; n: number; commit: string; source_line: string }
type Share = { value: number; n: number; href: string }
type Wait = { value: number; href: string }

export type HandedIn = {
  // Its commit in the lab, as the results name it, and the public one with the same tree.
  lab: string
  twin: string
  // Rounds of two crashes in a row, and crashes in other ways.
  rounds: Share
  ways: Share
  // Rounds of two crashes in a row on a third server, and the longest that a caller waited there after the first and the second crash, in seconds.
  // And the second crashes after which the USB controller for which its second Linux waits worked again.
  third: Share & { waits: [first: Wait, second: Wait]; back: Share }
  // What a third count says of the hundred crashes of an earlier build.
  hundred: { went: number; open: number; href: string }
}

export function handedIn(facts: Record<string, Fact>, readme: string, at: (path: string) => string): HandedIn {
  const own = facts['rented-11-rounds-held']
  const ways = Object.entries(facts).filter(([id]) => /^rented-12-[a-z]+-held$/.test(id)).map(([, fact]) => fact)
  const [other, first, second, back] = ['rounds-held', 'first-asks-s', 'second-asks-s', 'second-back'].map((id) => facts[`rented-13-${id}`])
  const ids = /lab ids: `([0-9a-f]{12})` = `([0-9a-f]{12})` and /.exec(readme)
  const counted = /with a restart before each crash: the machine went on after \[100 of 100\].* My \[third count\]\(([^)]+)\) of the same rounds says so of (\d+) and leaves (\d+) undecided\./.exec(readme)
  if (!own || !other || !first || !second || !back || !ids || !counted) throw new Error('results/facts.json or README.md does not say how the build that is handed in did')
  if (![own, ...ways, other, first, second, back].every(({ commit }) => commit.startsWith(ids[1]!))) throw new Error(`the README names ${ids[1]} as the build that is handed in, and the facts name another one`)
  if (own.n !== 10 || ways.length !== 5 || ways.some(({ n }) => n !== 5) || other.n !== 50) throw new Error('the pages say ten rounds, five other ways with five crashes each, and fifty rounds on a third server')
  if (back.value !== back.n) throw new Error('the pages say that the USB controller of the third server worked again after each second crash')
  const lineOf = ({ source_line }: Fact): string => source_line.split(':').map((part, i) => (i ? `#L${part}` : at(part))).join('')
  const wait = (fact: Fact): Wait => ({ value: fact.value, href: lineOf(fact) })
  const [page, part] = counted[1]!.split('#') as [string, string]
  return {
    lab: ids[1]!,
    twin: ids[2]!,
    rounds: { value: own.value, n: own.n, href: lineOf(own) },
    ways: { value: ways.reduce((sum, { value }) => sum + value, 0), n: 25, href: at('results/rented-12/README.md') },
    third: { value: other.value, n: other.n, href: lineOf(other), waits: [wait(first), wait(second)], back: { value: back.value, n: back.n, href: lineOf(back) } },
    hundred: { went: Number(counted[2]), open: Number(counted[3]), href: `${at(page)}#${part}` },
  }
}
