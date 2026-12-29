// Which build docs/LIMITS.md calls the 100-round build. Every other build on the pages is one from before it.
import type { Run } from './run.ts'

export const releaseIn = (limits: string): string | undefined => /\bthe 100-round build, `([0-9a-f]{7,40})`/i.exec(limits)?.[1]

// "vx 0.1.19+ayw.59704e324c85" is the build 59704e324c85.
export const buildIn = ({ version }: Pick<Run, 'version'>): string => version.replace(/^vx [^+]*\+(ayw\.)?/, '')
