// The light of the page. It belongs to the memory. While the work runs it fills the floor up to the edges of the screen.
// In the silence it is a pool around the foot of each memory. It is one circle on the floor that gets smaller or larger.
// It is painted on one flat sheet, as the camera of the scene sees the floor. Large discs in space cost too many frames.

// Where the camera stands. Lengths in pixels, angles in degrees.
export type Camera = {
  // How far it looks down on the floor.
  look: number
  // How far it has stepped back, and how far the picture has moved up the screen.
  back: number
  lift: number
  // How far the scene is turned, and how near it still is while it comes in.
  turn: number
  near: number
}

// Around the full light lies a ring of half light.
const RING = 1.3
const HALF = 0.36
// The pool of one memory reaches a little over the middle to the next one.
const POOL = 0.6
const STEPS = 60

const rad = (degrees: number): number => (degrees * Math.PI) / 180

function between(from: string, to: string, share: number): string {
  // The build may have written "#aabbcc" as "#abc".
  const parts = (hex: string): number[] => {
    const long = hex.length === 4 ? hex.replace(/[0-9a-f]/gi, '$&$&') : hex
    return [1, 3, 5].map((i) => parseInt(long.slice(i, i + 2), 16))
  }
  const [a, b] = [parts(from), parts(to)]
  return `rgb(${a.map((part, i) => Math.round(part + (b[i]! - part) * share)).join(' ')})`
}

export type Sheet = {
  // Reads the sizes of the screen and of the scene again.
  measure(): void
  // Tells whether the full light is there where the words stand.
  paint(amount: number, camera: Camera): boolean
}

export function sheet(world: HTMLElement): Sheet {
  const canvas = world.querySelector<HTMLCanvasElement>('.light')!
  const pen = canvas.getContext('2d')!
  let wide = 0
  let high = 0
  let dense = 1
  let lens = 1
  let line = 0
  let pitch = 0
  let feet: number[] = []
  let words = 0
  let full = ''
  let half = ''
  let dark = ''
  let empty = false

  function measure(): void {
    const look = getComputedStyle(world)
    const servers = [...world.querySelectorAll<HTMLElement>('.server')]
    wide = canvas.offsetWidth
    high = canvas.offsetHeight
    dense = Math.min(2, devicePixelRatio)
    canvas.width = Math.round(wide * dense)
    canvas.height = Math.round(high * dense)
    lens = parseFloat(look.perspective)
    line = world.querySelector<HTMLElement>('.room')!.offsetTop
    pitch = servers[0]!.offsetWidth
    feet = servers.map((_, i) => (i - (servers.length - 1) / 2) * pitch)
    const headline = world.querySelector<HTMLElement>('h1')!
    words = headline.offsetTop + headline.offsetHeight / 2
    full = look.getPropertyValue('--teal').trim()
    dark = look.getPropertyValue('--deep').trim()
    half = between(dark, full, HALF)
    empty = false
  }

  function paint(amount: number, camera: Camera): boolean {
    // In full light the ground of the page is all there is to see.
    if (amount >= 1) {
      if (!empty) pen.clearRect(0, 0, canvas.width, canvas.height)
      empty = true
      return true
    }
    empty = false
    const [sin, cos] = [Math.sin(rad(camera.look)), Math.cos(rad(camera.look))]
    const [turnSin, turnCos] = [Math.sin(rad(camera.turn)), Math.cos(rad(camera.turn))]
    const away = lens + camera.back - camera.near
    const [middle, foot] = [wide / 2, line + camera.lift]
    // A place on the floor, x to the right and z towards the visitor, as a place on the screen.
    const seen = (x: number, z: number): [number, number] => {
      const scale = lens / (away - z * cos)
      return [middle + x * scale, foot + z * sin * scale]
    }
    // How far from the scene the floor lies that the eye sees at a place of the screen.
    const reach = (px: number, py: number): number => {
      const y = py - foot
      const below = lens * sin + y * cos
      if (below <= 0) return Infinity
      const z = (y * away) / below
      const x = ((px - middle) * (away - z * cos)) / lens
      return Math.min(...feet.map((at) => Math.hypot(x - at, z)))
    }
    const rest = pitch * POOL
    const corners = [reach(0, 0), reach(wide, 0), reach(0, high), reach(wide, high)]
    const all = Math.min(rest * 60, Math.max(...corners) * 1.02)
    // The radius grows by equal shares, not by equal steps: then its edge crosses the screen evenly.
    const radius = rest * (all / rest) ** amount
    // Behind the eye there is no floor to paint.
    const last = (away * 0.94) / cos

    pen.setTransform(dense, 0, 0, dense, 0, 0)
    pen.fillStyle = dark
    pen.fillRect(0, 0, wide, high)
    // All half light lies under all full light.
    for (const [colour, r] of [[half, radius * RING], [full, radius]] as const) {
      pen.fillStyle = colour
      for (const at of feet) {
        const [x, z] = [at * turnCos, -at * turnSin]
        pen.beginPath()
        for (let i = 0; i < STEPS; i++) {
          const angle = (i / STEPS) * 2 * Math.PI
          pen.lineTo(...seen(x + r * Math.cos(angle), Math.min(last, z + r * Math.sin(angle))))
        }
        pen.fill()
      }
    }
    // At the top of the page one reads the headline. On the road one reads what lies in front of the servers.
    return radius >= reach(middle, camera.back === 0 ? words : (foot + high) / 2)
  }

  measure()
  return { measure, paint }
}
