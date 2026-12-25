// Finds the numbers in a page's visible text and says which of them no run file holds.
const HEX = /\b(?=[0-9a-f]*[a-f])(?=[0-9a-f]*\d)[0-9a-f]{7,40}\b/g
const NUMBER = /(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?/g

export type Known = { numbers: Set<string>; ids: string[] }

// Everything that a number on the page may come from: the text of the run files and of the facts file,
// and the short list of allowed numbers with their reasons.
export function known(sources: string[], allowed: { value: string; why: string }[]): Known {
  const numbers = new Set<string>()
  const ids: string[] = []
  for (const source of sources) {
    ids.push(...(source.match(HEX) ?? []))
    for (const n of source.replace(HEX, ' ').match(/\d+(?:\.\d+)?/g) ?? []) numbers.add(n)
  }
  for (const { value, why } of allowed) {
    if (!why.trim()) throw new Error(`the allowed number ${value} has no reason`)
    numbers.add(value)
  }
  return { numbers, ids }
}

export function numbersIn(text: string): string[] {
  const ids = text.match(HEX) ?? []
  const numbers = (text.replace(HEX, ' ').match(NUMBER) ?? []).map((n) => n.replaceAll(',', ''))
  return [...ids, ...numbers]
}

export function unknown(text: string, from: Known): string[] {
  return numbersIn(text).filter((n) => !from.numbers.has(n) && !from.ids.some((id) => id.startsWith(n)))
}
