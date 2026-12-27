// The line drawings are made by the scene scripts in art/ and committed. Here: that each one is small, plain and ours.
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'

const art = join(import.meta.dirname, '..', 'art')
const MAX_BYTES = 6000

test('each line drawing is under 6 KB, takes its colour from the page and holds nothing but lines', () => {
  const drawings = readdirSync(art).filter((name) => name.endsWith('.svg'))
  expect(drawings.length).toBeGreaterThan(0)
  for (const name of drawings) {
    const svg = readFileSync(join(art, name), 'utf8')
    expect(Buffer.byteLength(svg), name).toBeLessThanOrEqual(MAX_BYTES)
    expect(svg, name).toMatch(/^<svg xmlns="http:\/\/www\.w3\.org\/2000\/svg" viewBox="0 0 [\d.]+ [\d.]+"/)
    expect(svg, name).toContain('stroke="currentColor"')
    expect(svg, name).toContain('<title>')
    // Lines and the one filled shape only: no picture, no script, no text set in a font, no link to outside.
    expect(svg, name).not.toMatch(/<(image|script|text|foreignObject|use|style)\b|href=|url\(/)
    expect(svg.match(/<path /g)?.length ?? 0, name).toBeGreaterThanOrEqual(3)
    expect(svg, name).not.toMatch(/NaN|Infinity|e-\d/)
    // Each drawing has its scene script beside it.
    expect(readdirSync(art), name).toContain(name.replace(/\.svg$/, '.py').replaceAll('-', '_'))
  }
})
