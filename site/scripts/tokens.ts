// Turns tokens/tokens.json into src/styles/tokens.css and refuses a colour pair that is hard to read.
import { readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'

export type Pair = { text: string; ground: string; min: number; use?: string }
export type Tokens = {
  name: string
  color: Record<string, string>
  pairs: Pair[]
  type: Record<string, string>
  space: number[]
  shape: Record<string, string>
  motion: Record<string, string>
}

function luminance(hex: string): number {
  const m = /^#([0-9a-f]{6})$/i.exec(hex)
  if (!m?.[1]) throw new Error(`not a colour: ${hex}`)
  const [r, g, b] = [0, 2, 4].map((i) => {
    const c = parseInt(m[1]!.slice(i, i + 2), 16) / 255
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
  }) as [number, number, number]
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

// WCAG 2 contrast ratio of two colours.
export function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number]
  return (hi + 0.05) / (lo + 0.05)
}

function colour(tokens: Tokens, name: string): string {
  const hex = tokens.color[name]
  if (!hex) throw new Error(`no colour named ${name}`)
  return hex
}

export function underMin(tokens: Tokens): Pair[] {
  return tokens.pairs.filter((p) => contrast(colour(tokens, p.text), colour(tokens, p.ground)) < p.min)
}

export function css(tokens: Tokens): string {
  const lines = [
    ...Object.entries(tokens.color).map(([k, v]) => `--${k}: ${v};`),
    ...Object.entries(tokens.type).map(([k, v]) => `--type-${k}: ${v};`),
    ...tokens.space.map((px) => `--s-${px}: ${px}px;`),
    ...Object.entries(tokens.shape).map(([k, v]) => `--shape-${k}: ${v};`),
    ...Object.entries(tokens.motion).map(([k, v]) => `--${k.startsWith('ease') ? '' : 'time-'}${k}: ${v};`),
  ]
  return `/* Made by scripts/tokens.ts from tokens/tokens.json. Change it there. */\n:root {\n${lines.map((l) => `  ${l}`).join('\n')}\n}\n`
}

function main(args: string[]): number {
  const site = join(import.meta.dirname, '..')
  const at = args.indexOf('--tokens')
  const file = at >= 0 ? args[at + 1]! : join(site, 'tokens', 'tokens.json')
  const out = join(site, 'src', 'styles', 'tokens.css')
  const tokens = JSON.parse(readFileSync(file, 'utf8')) as Tokens
  const bad = underMin(tokens)
  for (const p of bad) {
    const ratio = contrast(colour(tokens, p.text), colour(tokens, p.ground)).toFixed(2)
    console.error(`${p.text} on ${p.ground}: ${ratio}, needs ${p.min}`)
  }
  console.log(`pairs checked: ${tokens.pairs.length}, under min: ${bad.length}`)
  if (bad.length > 0) return 1
  if (args.includes('--check')) {
    if (at < 0 && readFileSync(out, 'utf8') !== css(tokens)) {
      console.error('src/styles/tokens.css is not the generated one: run npm run tokens')
      return 1
    }
    return 0
  }
  writeFileSync(out, css(tokens))
  return 0
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exit(main(process.argv.slice(2)))
}
