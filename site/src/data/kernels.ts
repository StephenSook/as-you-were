// The builds of the kernel that are accepted, as raise/state/src/kernels.rs lists them. The program refuses every other one.
// So the pages count that list, and one more build in it changes their words by itself.
export type Kernel = { release: string; line: number }

export function kernelsIn(source: string): Kernel[] {
  const lines = source.split(/\r?\n/)
  const from = lines.findIndex((line) => line.startsWith('const TRIED: '))
  const length = lines.slice(from).findIndex((line) => line.startsWith(']'))
  const kernels = from < 0 || length < 0 ? [] : lines.slice(from, from + length).flatMap((line, i) => {
    const release = /^[^/]*"(\d+\.\d+\.\d+-\d+-[a-z]+)"/.exec(line)?.[1]
    return release ? [{ release, line: from + i + 1 }] : []
  })
  if (kernels.length === 0 || new Set(kernels.map(({ release }) => release)).size < kernels.length)
    throw new Error('raise/state/src/kernels.rs does not list the kernels in the form that the pages know')
  return kernels
}
