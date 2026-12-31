// The evidence page: flat, calm, and every number in its tables is a link to the line of the raw file that holds it.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import type { Counted, Session, Tally } from '../src/data/run.ts'
import { dayOf } from '../src/stage/render.ts'
import { expect, shown, test } from './serve.ts'

const repo = join(import.meta.dirname, '..', '..')
const ids = ['three', 'real', 'one'] as const
// The table has one series more. There only one of three servers crashes, and there is no film of it.
const counted = [...ids, 'one-of-three']
const lines = (path: string): string[] => readFileSync(join(repo, path), 'utf8').split('\n')

test('each number in a table is a link to a line of a raw file, and that line holds the number', async ({ page, run }) => {
  await page.goto('/evidence/')
  const cells = await page.locator('td.num').evaluateAll((all) => all.map((td) => td.querySelector('a')?.getAttribute('href') ?? ''))
  expect(cells.length).toBeGreaterThan(40)
  for (const href of cells) expect(href).toMatch(/^https:\/\/github\.com\/[^/]+\/[^/]+\/blob\/[0-9a-f]{40}\/.+#L\d+(-L\d+)?$/)

  // The rows of the four charts: each one is an answer in the raw file.
  for (const id of ids)
    for (const [name, round] of [['run', run(id)], ['control', run(id).plain]] as const) {
      const rows = await page.locator(`figure:has([data-${name}="${id}"]) table.rows tbody tr`).evaluateAll((all) =>
        all.map((tr) => [...tr.querySelectorAll('td.num')].map((td) => [td.textContent ?? '', td.querySelector('a')!.getAttribute('href')!])),
      )
      expect(rows.length).toBeGreaterThan(10)
      const raw = lines(`${round.folder}/${round.answers}`)
      for (const [[time, href], [value]] of rows as [[string, string], [string, string]][]) {
        expect(href).toContain(`/blob/${round.kept}/${round.folder}/${round.answers}#L`)
        const [t, count] = [time, value].map((text) => Number(text.replaceAll(',', '')))
        const line = Number(href.split('#L')[1])
        expect(raw[line - 1]).toContain(`"count":${count}`)
        expect(round.samples).toContainEqual([t, count])
      }
    }
})

test('the table of all rounds has one row for my change and one for virtax alone, and hides no loss', async ({ page, run }) => {
  await page.goto('/evidence/')
  const table = page.locator('table.counts')
  await expect(table.locator('tr[data-tally]')).toHaveCount(2 * counted.length + 4)
  for (const id of counted) {
    const mine: Tally = run(id)
    const share = (some: Counted, all: Counted) => `${shown(some.value)} of ${shown(all.value)}`
    for (const round of [mine, mine.plain!]) {
      const row = table.locator(`tr[data-round="${round.folder}"]`)
      await expect(row.locator('td')).toHaveText([
        shown(round.rounds.value),
        share(round.went_on, round.of),
        round === mine ? mine.longest!.text : 'started again',
        round.writes ? share(round.writes.kept, round.writes.of) : 'not counted',
      ])
      await expect(row).toHaveClass(round === mine ? '' : 'control')
      if (id === 'one-of-three') await expect(row.locator('th')).toHaveText(round === mine ? 'One of three virtual servers crashes, with my change' : 'The same on virtax v0.1.19 alone')
    }
    // What the judges said of the lost machine. The caller's own file was written before anybody judged.
    const { again } = mine.plain!
    await expect(table.locator(`tr[data-round="${mine.plain!.folder}"] a`, { hasText: 'started again' }))
      .toHaveAttribute('href', new RegExp(`/${mine.plain!.folder}/${again.file}#L${again.line}$`))
  }
  // Each wait stands there as its row has it. The seconds of a row were rounded before, so the page says "about".
  for (const id of counted) {
    const { text, holds } = run(id).longest!
    expect(holds).toContain(text.endsWith(' ms') ? `"silence_ms":${text.replace(/\D/g, '')}` : `silent for ${/^about (.*)$/.exec(text)![1]!}`)
  }
  expect(await page.content()).not.toContain('verdict.json')
  // The reader has to know which machines are counted when some servers stayed up. No film and no chart is there to tell it.
  await expect(page.locator('p', { hasText: 'only its own machines are counted' })).toHaveText('Where one of three virtual servers crashes, only its own machines are counted.')
  await expect(page.locator('main section[id]:not(#session, #real-hundred, #real-hundred-round, #kubernetes)')).toHaveCount(ids.length)
  // Virtax is built so that such a write can be lost, and its makers say it. The page lets them.
  const said = page.locator('p', { hasText: 'no fault of virtax' })
  const [theirs, where] = [said.locator('a').first(), 'https://docs.virtax.dev/concepts/disks']
  await expect(theirs).toHaveText("A worker that fails without warning loses what it hadn't pushed, at most 2 GiB per disk.")
  await expect(theirs).toHaveAttribute('href', where)
  // The report on the cluster says the same with the same sentence.
  expect(readFileSync(join(repo, 'docs', 'CLUSTER-TEST.md'), 'utf8')).toContain(`(${where}) says: "${await theirs.textContent()}"`)
})

test('each row of the table stands under the build that it is about, and a row of another build cannot be missed', async ({ page, run }) => {
  await page.goto('/evidence/')
  const builds = new Map<string, string[]>()
  for (const id of ['three-next', 'three', 'real', 'real-hundred', 'one', 'one-of-three', 'public']) {
    const build = run(id).version.split('+')[1]!.replace('ayw.', '')
    builds.set(build, [...(builds.get(build) ?? []), id])
  }
  expect(builds.size, 'the sample has three').toBeGreaterThan(2)
  const groups = await page.locator('table.counts tbody').evaluateAll((all) => all.map((group) => ({
    head: group.querySelector('.build')!.textContent, ids: [...new Set([...group.querySelectorAll<HTMLElement>('[data-tally]')].map((row) => row.dataset.tally))],
  })))
  expect(groups).toEqual([...builds].map(([build, ids]) => ({ head: `My build ${build}`, ids })))
  await expect(page.locator('p', { hasText: 'more than one build' })).toHaveText('My rounds are from more than one build. The table has the name of the build over its rows.')
  // The head of a group is seen at a glance: it is a band, as wide as the table.
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 })
    for (const head of await page.locator('table.counts .build').all()) {
      const [own, table] = [(await head.boundingBox())!, (await page.locator('table.counts').boundingBox())!]
      expect(own.width).toBeGreaterThan(table.width - 2)
      expect(await head.evaluate((el) => getComputedStyle(el).backgroundColor)).not.toBe('rgba(0, 0, 0, 0)')
    }
  }
  // The round of each chart names its build too.
  for (const id of ids) await expect(page.locator(`figure:has([data-run="${id}"]) figcaption`)).toHaveText(`With my change build ${run(id).version.split('+')[1]!.replace('ayw.', '')}`)
})

test('the jobs on public computers have a pair of rows, and the page says what was lost and what has no verdict', async ({ page, run }) => {
  await page.goto('/evidence/')
  const mine: Tally = run('public')
  const { lost: [lost], cause, unjudged } = mine.jobs!
  const rows = page.locator('tr[data-tally="public"]')
  await expect(rows.locator('th')).toHaveText(['One virtual server crashes on a public computer of GitHub, with my change', 'The same on virtax v0.1.20 alone'])
  await expect(rows.first().locator('td')).toHaveText([shown(mine.rounds.value), `${shown(mine.went_on.value)} of ${shown(mine.of.value)}`, 'not measured', 'not counted'])
  await expect(rows.last().locator('td')).toHaveText([shown(mine.plain!.rounds.value), `0 of ${shown(mine.plain!.of.value)}`, 'started again', 'not counted'])
  expect(mine.went_on.value).toBeLessThan(mine.of.value)
  const said = page.locator('p', { hasText: 'On the computers of GitHub' })
  await expect(said).toHaveText(`On the computers of GitHub: 1 of the ${mine.of.value} rounds is lost: "${lost!.text}". The machine went on, but its old connection gave its last answer ${lost!.after} s after the crash. Why is not known. ` +
    `${unjudged.value} more ended without a verdict: ${unjudged.why.map(({ text, times }) => `"${text}" (${times})`).join(', ')}.`)
  const hrefs = await said.locator('a').evaluateAll((all) => all.map((a) => a.getAttribute('href')!.replace(/^.*\/blob\/[0-9a-f]{40}\//, '')))
  expect(hrefs).toEqual([lost!, cause!, unjudged, ...unjudged.why].map(({ path, line }) => `${path}#L${line}`))
})

test('the same crash with another build has a row of its own under that build', async ({ page, run }) => {
  await page.goto('/evidence/')
  const next: Tally = run('three-next')
  const row = page.locator('tr[data-tally="three-next"]')
  await expect(row).toHaveCount(1)
  await expect(row.locator('th')).toHaveText('Three virtual servers crash together, with my change')
  await expect(row.locator('td')).toHaveText([shown(next.rounds.value), `${shown(next.went_on.value)} of ${shown(next.of.value)}`, next.longest!.text, `${shown(next.writes!.kept.value)} of ${shown(next.writes!.of.value)}`])
  await expect(page.locator('tbody', { has: row }).locator('.build')).toHaveText(`My build ${next.version.split('+')[1]!}`)
})

test('the long series has a part of its own: each load with its count, and a bar for each crash on a scale that never moves', async ({ page, run }) => {
  const { loads, rounds, version, longest } = run('real-hundred') as unknown as Tally
  const { each, shortest, over, least, sure, same, plan } = loads!
  await page.goto('/evidence/')
  const part = page.locator('#real-hundred')
  await expect(part.locator('h2')).toHaveText(`${rounds.value} crashes of one real server`)
  await expect(part.locator('p').first()).toHaveText(`I crashed its Linux under two loads. The machine went on after ${rounds.value} of ${rounds.value} crashes. This was build ${version.split('+')[1]!}.`)
  await expect(part.locator('figcaption')).toHaveText(`One bar for each crash: how long its caller heard nothing, from ${shown(shortest.value)} to ${shown(loads!.longest.value)} ms. In ${over.value} of them it was more than 3 s. "${same.text}." The caller's own TCP asked again later.`)
  await expect(part.locator('p').last()).toHaveText(`If the rounds are independent and each has the same chance, the true share for crashes like these is at least ${least.value}%, ${sure.text}. My rounds cannot show that they are: it was one server, under two loads. ${plan.text}. All rounds`)
  await expect(part.locator('table tbody tr')).toHaveText(each.map(({ name, words, went_on, of }) => `${name}: ${words.text}${went_on.value} of ${of.value}`))
  await expect(page.locator('tr[data-tally="real-hundred"] th')).toHaveText('One real server crashes under two loads, with my change')
  await expect(page.locator('tr[data-tally="real-hundred"] td').nth(2)).toHaveText(longest!.text)
  // virtax alone was not crashed under these loads. It has its row at the short series, and here it stands only beside the round with a film.
  await expect(page.locator('tr[data-tally="real-hundred"]')).toHaveCount(1)
  const first = page.locator('#real-hundred-round')
  await expect(first.locator('h2')).toHaveText(`The first of the ${rounds.value} crashes`)
  await expect(first.locator('a', { hasText: 'Play it' })).toHaveAttribute('href', '../?run=real-hundred')
  await expect(first.locator('svg.chart[data-run="real-hundred"]')).toHaveCount(1)
  await expect(first.locator('svg.chart[data-control="real-hundred"]')).toHaveCount(1)

  // The scale is a rule from before the data: from 0 to 4 s, so that no choice of the range makes a wait look short.
  const drawing = part.locator('svg.waits')
  await expect(drawing).toHaveAttribute('data-y0', '0')
  await expect(drawing).toHaveAttribute('data-y1', '4000')
  await expect(drawing.locator('.tick')).toHaveText(['0', '2 s', '4 s'])
  const { bars, zero, top } = await drawing.evaluate((svg) => {
    const lines = [...svg.querySelectorAll('.grid')].map((line) => Number(line.getAttribute('y1')))
    return { zero: lines[0]!, top: lines[2]!, bars: [...svg.querySelectorAll('g')].map((group) => [...group.querySelectorAll('rect')].map((bar) => ({ said: bar.textContent, y: Number(bar.getAttribute('y')), high: Number(bar.getAttribute('height')) }))) }
  })
  expect(bars.map((group) => group.map(({ said }) => said))).toEqual(each.map(({ name, waits }) => waits.map(([round, ms]) => `${round}, ${name}: ${shown(ms)} ms`)))
  for (const [i, group] of bars.entries())
    for (const [j, { y, high }] of group.entries()) {
      expect(y + high).toBeCloseTo(zero, 0)
      expect(high / (zero - top)).toBeCloseTo(each[i]!.waits[j]![1] / 4000, 2)
    }
})

test('the page begins with what is proved, and leads to the counts, the limits and the changes', async ({ page, run }) => {
  await page.goto('/evidence/')
  const { went_on, of } = run('real-hundred')
  await expect(page.locator('h1')).toHaveText(`${shown(went_on.value)} of ${shown(of.value)} crashes of a real server: the machine went on.`)
  // The font would push the colon into the r before it. Each r has the same room, whatever comes after it.
  // Under it, in the same window, how the same crash went on virtax alone, with the lines that count it.
  const { plain } = run('real-hundred')
  const beside = page.locator('h1 + .beside')
  await expect(beside).toHaveText(`virtax ${plain.version.replace('vx ', 'v')} alone, on ${dayOf(plain)}: ${shown(plain.went_on.value)} of ${shown(plain.of.value)}. Each time the machine was lost, and started again from its disk.`)
  await expect(beside.locator('a')).toHaveText(`${shown(plain.went_on.value)} of ${shown(plain.of.value)}`)
  await expect(beside.locator('a')).toHaveAttribute('href', new RegExp(`/blob/${plain.went_on.kept}/${plain.went_on.path}#L${plain.went_on.line}(-L\\d+)?$`))
  for (const [width, height] of [[1440, 900], [1280, 720], [390, 844], [320, 568]] as const) {
    await page.setViewportSize({ width, height })
    await expect(beside, `at ${width}`).toBeInViewport({ ratio: 1 })
  }
  await page.setViewportSize({ width: 1440, height: 900 })
  const room = await page.locator('h1').evaluate((h1) => {
    const text = h1.firstChild as Text
    return [...text.data.matchAll(/r/g)].map(({ index }) => {
      const letter = document.createRange()
      letter.setStart(text, index)
      letter.setEnd(text, index + 1)
      return Math.round(letter.getBoundingClientRect().width)
    })
  })
  expect(room.length).toBeGreaterThan(2)
  expect(new Set(room).size).toBe(1)
  await expect(page.locator('main section').first()).toHaveAttribute('id', 'real-hundred')
  // The name has the mark of the first page.
  const [sign, front] = [page.locator('header .name svg'), await (await page.request.get('/')).text()]
  await expect(sign).toBeVisible()
  expect(front).toContain(`d="${await sign.locator('path').getAttribute('d')}"`)
  const ways = page.locator('header nav a')
  await expect(ways).toHaveText(['How it works', 'Counts', 'Limits', 'Changes', 'Count a test on virtual servers', 'Live', 'Code'])
  for (const name of ['Counts', 'Limits', 'Changes']) {
    const way = ways.filter({ hasText: name })
    await way.click()
    await expect(page.locator((await way.getAttribute('href'))!)).toBeInViewport()
  }
  await expect(ways.nth(4)).toHaveAttribute('href', '../count/')

  // The first limits can be read without opening the list, and each is a sentence of the file.
  const first = await page.locator('section:has(> #limits) > ul > li').allTextContents()
  const file = readFileSync(join(repo, 'docs', 'LIMITS.md'), 'utf8')
  const own = file.slice(file.indexOf('## What to know first'), file.indexOf('\n## ', file.indexOf('## What to know first') + 1))
  expect(first.length).toBe(own.match(/^- /gm)!.length)
  expect(first.length).toBeGreaterThan(5)
  for (const said of first) expect(own).toContain(`- **${said}**`)
})

test('the open transaction is the next thing on the page: line for line as in its file, and the same moment on the same height', async ({ page, run }) => {
  const talk = run('session') as unknown as Session
  await page.goto('/evidence/')
  await expect(page.locator('main section').nth(1)).toHaveAttribute('id', 'session')
  const sides = page.locator('#session .talk')
  await expect(sides).toHaveCount(2)
  await expect(sides.locator('figcaption')).toHaveText([/^With my change/, /^virtax v0\.1\.19 alone/])
  for (const [i, side] of [talk, talk.plain].entries()) {
    const raw = lines(`${side.folder}/${side.file}`)
    const said = await sides.nth(i).locator('li').evaluateAll((all) => all.map((li) => ({ text: li.querySelector('code')?.textContent ?? li.textContent!, href: li.querySelector('a')?.getAttribute('href') })))
    // Whole lines, and dots where the file has others between two of them. Nobody reads more than this in ten seconds.
    expect(said.length).toBeLessThan(16)
    let before = Infinity
    for (const { text, href } of said) {
      if (!href) {
        expect(text.trim()).toBe('...')
        before = -1
        continue
      }
      const line = Number(href.split('#L')[1])
      expect(href).toContain(`/blob/${side.kept}/${side.folder}/${side.file}#L`)
      expect(raw[line - 1]!.slice(11)).toBe(text)
      if (before !== Infinity && before !== -1) expect(line, 'no dots, so this is the next line').toBe(before + 1)
      before = line
    }
    // No line after the last one is left out in silence.
    expect(raw.slice(before).join('').trim()).toBe('')
    // What is the same before and after the crash is marked, and nothing else.
    await expect(sides.nth(i).locator('mark')).toHaveText(i === 0 ? [...side.names, ...side.names] : side.names)
    await expect(sides.nth(i).locator('[data-part="panic"] li')).toHaveCount(1)
  }
  await expect(sides.nth(0).locator('li').last()).toContainText('COMMIT')
  await expect(sides.nth(1).locator('li').last()).toContainText('psql has ended')
  await expect(page.locator('#session')).toContainText(`${shown(talk.went_on.value)} of ${shown(talk.of.value)}`)
  await expect(page.locator('#session')).toContainText(`${shown(talk.plain.went_on.value)} of ${shown(talk.plain.of.value)}`)

  const tops = () => sides.evaluateAll((all) => all.map((side) => Object.fromEntries([...side.querySelectorAll<HTMLElement>('[data-part]')].map((part) => [part.dataset.part!, Math.round(part.getBoundingClientRect().top)]))))
  for (const width of [1440, 1024]) {
    await page.setViewportSize({ width, height: 900 })
    const [mine, theirs] = await tops()
    for (const part of ['begin', 'before', 'panic', 'after']) expect(mine![part], `${part} at ${width}`).toBe(theirs![part])
    // All of it fits on one screen.
    const height = await page.locator('#session .talks').evaluate((el) => el.getBoundingClientRect().height)
    expect(height, `at ${width}`).toBeLessThan(820)
  }
  // On a phone one stands under the other.
  await page.setViewportSize({ width: 390, height: 844 })
  const [mine, theirs] = await tops()
  expect(mine!.end).toBeLessThan(theirs!.begin!)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
})

for (const id of ids)
  test(`${id}: the chart says what it shows, and its range comes from the data by the rule`, async ({ page, run }) => {
    const data = run(id)
    const panics = data.events.filter((e) => e.step === 'panic')
    // The rule, fixed before the data: from 2 s before the first panic to 5 s after, lowest to highest count in that time.
    // A run with a crash sooner than that is in chart.test.ts.
    const from = panics[0]!.t_ms - 2000
    const to = panics[0]!.t_ms + 5000
    const inside = data.samples.filter(([t]) => t >= from && t <= to)
    const counts = inside.map(([, count]) => count)

    await page.goto('/evidence/')
    const chart = page.locator(`svg.chart[data-run="${id}"]`)
    await expect(chart).toHaveAttribute('data-y0', String(Math.min(...counts)))
    await expect(chart).toHaveAttribute('data-y1', String(Math.max(...counts)))
    await expect(chart).toHaveAttribute('data-t0', String(from))
    await expect(chart).toHaveAttribute('data-t1', String(to))
    expect((await chart.locator('title').first().textContent())!.length).toBeGreaterThan(10)
    const desc = (await chart.locator('desc').textContent())!
    expect(desc).toContain(`${shown(data.pause_ms)} ms`)
    await expect(chart.locator('.panic')).toHaveCount(panics.length)
    await expect(page.locator(`figure:has([data-run="${id}"]) table.rows tbody tr`)).toHaveCount(inside.length)
    // The line is not drawn through the silence: it has one piece before the pause and one after.
    expect(((await chart.locator('path.count').getAttribute('d')) ?? '').match(/M/g)?.length).toBe(2)
  })

test('virtax alone has its own chart on the same scale, its line ends with the last answer, and it says how it ended', async ({ page, run }) => {
  await page.goto('/evidence/')
  // The long series has its first round here.
  const all = [...ids, 'real-hundred']
  await expect(page.locator('svg.chart[data-run]')).toHaveCount(all.length)
  await expect(page.locator('svg.chart[data-control]')).toHaveCount(all.length)
  for (const id of all) {
    const { plain } = run(id)
    const figure = page.locator(`figure:has([data-control="${id}"])`)
    await expect(figure.locator('figcaption')).toHaveText('virtax v0.1.19 alone')
    await expect(figure.locator('.silence')).toHaveCount(1)
    await expect(figure.locator('.note', { hasText: 'no answer any more' })).toHaveCount(1)
    expect(((await figure.locator('path.count').getAttribute('d')) ?? '').match(/M/g)?.length).toBe(1)
    await expect(figure.locator('.value')).toHaveText([shown(plain.samples.at(-1)![1])])
    const [time, { text, broke }] = [shown(plain.lost.t_ms), plain.lost]
    await expect(figure.locator('.console')).toContainText(broke
      ? `The connection broke at ${time} ms: ${text}. The machine started again: ${plain.again.text}.`
      : `No answer came on the connection any more. At ${time} ms the caller stopped waiting, because a new start of the machine had answered on another one: ${text}. The programs that judge the round say: ${plain.again.text}.`)

    const order = 'The files of this round have the time of the order to crash, and not that of the panic. The chart shows the order.'
    await expect(figure.getByText(order)).toHaveCount(plain.times === 'ns' ? 1 : 0)
    await expect(figure.locator('.note.word')).toHaveText(plain.times === 'ns' ? 'order' : 'panic')

    // Both charts have the same scale, in time and in count, so that they can be compared.
    const span = async (of: string, axis: 't' | 'y') => {
      const el = page.locator(`svg.chart[${of}="${id}"]`)
      return Number(await el.getAttribute(`data-${axis}1`)) - Number(await el.getAttribute(`data-${axis}0`))
    }
    for (const axis of ['t', 'y'] as const) expect(await span('data-control', axis), axis).toBe(await span('data-run', axis))
  }
})

test('when the judges looked at one machine of several, the page says how many there were', async ({ page, run }) => {
  await page.goto('/evidence/')
  const { on_server, folder, kept } = run('one')
  const said = page.locator('#one > p', { hasText: 'programs that judge' })
  await expect(said).toHaveText(`This server ran ${on_server!.value} machines. The programs that judge a round looked at one of them, and the chart shows that one. virtax alone had one machine, and another program measured it.`)
  await expect(said.locator('a')).toHaveAttribute('href', new RegExp(`/blob/${kept}/${folder}/${on_server!.file}#L${on_server!.line}$`))
  // The real server had one machine, and the page says where the one was that called it.
  const real = run('real')
  const words = page.locator('#real > p')
  await expect(words.nth(1)).toHaveText('This server ran 1 machine.')
  await expect(words.nth(1).locator('a')).toHaveAttribute('href', new RegExp(`/blob/${real.kept}/${real.folder}/${real.on_server!.file}#L${real.on_server!.line}$`))
  // Of three servers that crash together every machine was judged.
  await expect(page.locator('#three > p', { hasText: 'programs that judge' })).toHaveCount(0)
})

test('the way to run it is the one of the README', async ({ page }) => {
  await page.goto('/evidence/')
  const command = (await page.locator('.evidence pre').textContent())!
  const readme = lines('README.md')
  expect(command).toContain('./try')
  expect(readme).toContain(command)
  expect(readme).toContain('## Try it')
})

test('beside each chart stands what the console of the server said: its panic, and the Linux after it', async ({ page, run }) => {
  await page.goto('/evidence/')
  for (const id of ids)
    for (const [name, round] of [['run', run(id)], ['control', run(id).plain]] as const) {
      const links = page.locator(`figure:has([data-${name}="${id}"]) .console ol a`)
      await expect(links).toHaveText(round.console.lines.map(({ text }) => text))
      await expect(links.first()).toContainText('Kernel panic')
      const raw = lines(`${round.folder}/${round.console.file}`)
      for (const [i, { line, text }] of round.console.lines.entries()) {
        await expect(links.nth(i)).toHaveAttribute('href', new RegExp(`/${round.folder}/${round.console.file}#L${line}$`))
        expect(raw[line - 1]).toContain(text)
      }
      // Only the second Linux of a crash is given the place of the dead one.
      expect(round.console.lines.some(({ text }) => text.includes('elfcorehdr'))).toBe(name === 'run')
    }
})

test('no command and no row of a log is cut off at the edge, at any width', async ({ page }) => {
  await page.goto('/evidence/')
  for (const width of [1440, 1024, 768, 390]) {
    await page.setViewportSize({ width, height: 900 })
    const cut = await page.locator('pre, .console, .talk ol, .talk li').evaluateAll((all) => all.filter((el) => el.scrollWidth > el.clientWidth + 1).map((el) => el.textContent!.trim().slice(0, 40)))
    expect(cut, `at ${width}`).toEqual([])
  }
  expect(await page.locator('pre').count()).toBeGreaterThan(0)
})

test('a tablet shows the table as a table, and all of it', async ({ page }) => {
  await page.setViewportSize({ width: 768, height: 1024 })
  await page.goto('/evidence/')
  const cells = await page.locator('table.counts tr[data-tally]').first().locator('th, td').evaluateAll((all) => all.map((cell) => cell.getBoundingClientRect()).map(({ top, right }) => ({ top, right })))
  expect(new Set(cells.map(({ top }) => Math.round(top))).size, 'one row').toBe(1)
  for (const { right } of cells) expect(right).toBeLessThanOrEqual(768)
  const heads = await page.locator('table.counts thead th').evaluateAll((all) => all.map((th) => th.getBoundingClientRect().height))
  expect(Math.min(...heads)).toBeGreaterThan(20)
})

test('on a phone the whole page can be read without moving it sideways', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/evidence/')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
  const cut = await page.locator('table.counts td, table.counts th[scope="row"], svg.chart, .console, .console a').evaluateAll((all) =>
    all.map((el) => el.getBoundingClientRect()).filter(({ left, right, width }) => width === 0 || left < 0 || right > innerWidth).length)
  expect(cut).toBe(0)
  // The head of the table is gone there, so each number has its name beside it.
  const names = await page.locator('table.counts tr[data-tally]').first().locator('td').evaluateAll((all) => all.map((td) => getComputedStyle(td, '::before').content))
  expect(names).toEqual(['"Rounds"', '"Machines that went on"', '"Longest wait of a caller"', '"Confirmed writes that survived"'])
  // The letters of the chart, in px of the screen.
  const small = await page.locator('svg.chart').evaluateAll((all) => all.flatMap((svg) => {
    const share = svg.getBoundingClientRect().width / (svg as SVGSVGElement).viewBox.baseVal.width
    return [...svg.querySelectorAll('text')].filter((el) => el.getBoundingClientRect().width > 0).map((el) => parseFloat(getComputedStyle(el).fontSize) * share)
  }))
  expect(small.length).toBeGreaterThan(10)
  expect(Math.min(...small)).toBeGreaterThanOrEqual(12)
})
