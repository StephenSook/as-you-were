// The builds of the kernel on which machines are protected, as raise/state/src/kernels.rs lists them. On every other one `raise status`
// says no. So the pages count that list, and one more build in it changes their words by itself.
export type Kernel = { release: string; ubuntu: string; line: number }

export function kernelsIn(source: string): Kernel[] {
  const lines = source.split(/\r?\n/)
  const from = lines.findIndex((line) => line.startsWith('const TRIED: '))
  const length = lines.slice(from).findIndex((line) => line.startsWith(']'))
  const kernels = from < 0 || length < 0 ? [] : lines.slice(from, from + length).flatMap((line, i, all) => {
    const release = /^[^/]*"(\d+\.\d+\.\d+-\d+-[a-z]+)"/.exec(line)?.[1]
    // The line before it says of which Ubuntu it is. With several builds rustfmt puts the bracket of each one between the two.
    const above = all[i - 1]?.trim() === '[' ? all[i - 2] : all[i - 1]
    const [, ubuntu = '', named] = /^\s*\/\/ Ubuntu (\d+\.\d+), linux-image-(\S+)\.$/.exec(above ?? '') ?? []
    return release ? [{ release, ubuntu: named === release ? ubuntu : '', line: from + i + 1 }] : []
  })
  if (kernels.length === 0 || kernels.some(({ ubuntu }) => !ubuntu) || new Set(kernels.map(({ release }) => release)).size < kernels.length)
    throw new Error('raise/state/src/kernels.rs does not list the kernels in the form that the pages know')
  return kernels
}

// The one sentence on it for all pages. `name` can make a link of the build.
export function kernelLimit<K extends Kernel>(kernels: K[], name: (one: K) => string = ({ release }) => release): string {
  const each = kernels.map((one) => `${name(one)} of Ubuntu ${one.ubuntu}`).join(', ')
  return `So far machines are protected on ${buildsOf(kernels)} only${kernels.length === 1 ? ',' : ':'} ${each}.`
}

const buildsOf = ({ length }: Kernel[]): string =>
  length === 1 ? 'one kernel build' : `${['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine'][length] ?? length} kernel builds`

// Beside the button of the first page there is room for one name. Of several it says how many, and its link leads to the names.
export const kernelShort = (kernels: Kernel[]): string =>
  kernels.length === 1 ? kernelLimit(kernels) : `So far machines are protected on ${buildsOf(kernels)} only.`
