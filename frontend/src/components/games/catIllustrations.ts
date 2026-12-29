const ink = '#534249'

export const catIllustrations = [
  {
    fur: '#fff8ea', patch: '#e9a645', stripe: '#bc7837', x: 43, y: 34, tilt: -13,
    body: 'M30 46 Q16 57 19 77 Q21 90 40 90 L66 90 Q74 87 65 82 L60 80 Q63 71 77 70 Q81 67 73 64 L60 61 Q58 45 49 44Z',
    tail: 'M23 77 C3 75 7 98 27 92 Q40 87 46 73',
    legs: 'M37 65 Q31 78 40 81 Q48 81 51 88 M51 84 Q55 84 58 89',
    patchPath: 'M15 66 Q27 69 33 91 L14 93Z',
  },
  {
    fur: '#fff8ef', patch: '#d79262', stripe: '#635464', x: 53, y: 35, tilt: 12,
    body: 'M39 47 Q27 60 31 78 Q34 93 54 92 Q72 93 75 83 Q78 75 67 63 L65 47Z',
    tail: 'M65 86 Q93 89 91 68 Q90 58 84 57',
    legs: 'M43 65 Q42 79 49 84 L48 90 M58 66 Q57 78 61 85 L58 91',
    patchPath: 'M65 58 Q83 62 79 87 Q73 82 64 84 Q55 75 65 58Z',
  },
  {
    fur: '#fff9f0', patch: '#5d5261', stripe: '#574856', x: 42, y: 42, tilt: -7,
    body: 'M32 52 Q50 49 59 64 Q75 69 77 81 Q78 91 63 90 L24 90 Q15 89 20 84 Q26 78 28 68Z',
    tail: 'M72 83 C93 88 99 73 87 67',
    legs: 'M52 74 Q43 80 51 88 M32 77 Q38 82 33 89',
    patchPath: 'M53 57 Q80 59 85 84 Q72 89 61 79 Q51 71 53 57Z',
  },
  {
    fur: '#f6f3ea', patch: '#8999a7', stripe: '#536779', x: 56, y: 34, tilt: 8,
    body: 'M46 43 Q32 55 35 75 Q37 89 54 91 Q72 93 78 86 Q83 78 72 65 L67 47Z',
    tail: 'M43 85 Q19 94 10 76 Q7 70 10 67',
    legs: 'M45 68 Q40 79 48 87 L54 89 M64 63 Q70 70 67 75',
    patchPath: 'M70 49 Q57 63 61 72 Q66 76 63 92 L84 93 L85 63Z',
  },
  {
    fur: '#f6e2c5', patch: '#a97d72', stripe: '#89665f', x: 34, y: 51, tilt: -9,
    body: 'M35 55 Q54 42 73 53 Q84 60 81 73 Q78 83 65 83 L20 84 Q13 84 16 79 Q18 75 27 74Z',
    tail: 'M77 71 Q90 66 88 49 Q86 35 80 35',
    legs: 'M46 70 Q42 77 50 81 M60 68 Q67 69 67 75',
    patchPath: 'M69 52 Q87 57 84 77 Q77 83 72 76 Q77 65 69 52Z',
  },
  {
    fur: '#817181', patch: '#6b5d71', stripe: '#605164', x: 53, y: 38, tilt: -15,
    body: 'M43 48 Q28 56 28 76 Q29 90 47 90 Q69 95 74 80 Q78 67 64 48Z',
    tail: 'M68 83 C88 98 98 79 86 76 Q80 74 79 80',
    legs: 'M42 66 Q35 78 45 86 L49 89 M59 68 Q61 77 55 87',
    patchPath: 'M43 52 Q51 52 58 58 Q63 69 53 81 Q43 77 39 68Z',
  },
]

export function drawCat(ctx: CanvasRenderingContext2D, coat: number, face: boolean) {
  const cat = catIllustrations[coat]
  ctx.setTransform(2, 0, 0, 2, 0, 0)
  ctx.clearRect(0, 0, 100, 100)
  ctx.lineJoin = 'round'
  ctx.lineCap = 'round'

  function paint(path: string, fill?: string, stroke?: string, width = 1.5) {
    const shape = new Path2D(path)
    if (fill) { ctx.fillStyle = fill; ctx.fill(shape) }
    if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = width; ctx.stroke(shape) }
  }

  function dot(x: number, y: number, rx: number, ry: number, color: string) {
    ctx.beginPath()
    ctx.ellipse(x, y, rx, ry, 0, 0, Math.PI * 2)
    ctx.fillStyle = color
    ctx.fill()
  }

  if (!face) {
    dot(50, 91, 36, 4, '#67443b16')
    paint(cat.tail, undefined, ink, 10)
    paint(cat.tail, undefined, cat.patch, 7)
    if (coat === 0 || coat === 3) {
      ctx.save()
      ctx.setLineDash([2, 9])
      paint(cat.tail, undefined, cat.stripe, 7)
      ctx.restore()
    }
    paint(cat.body, cat.fur, ink)
    ctx.save()
    ctx.clip(new Path2D(cat.body))
    paint(cat.patchPath, coat === 5 ? '#af9fac' : cat.patch)
    ctx.restore()
    paint(cat.legs, undefined, ink, 1.3)
    return
  }

  ctx.save()
  ctx.translate(cat.x, cat.y)
  ctx.rotate(cat.tilt * Math.PI / 180)
  const head = 'M-19 -5 Q-24 -19 -23 -24 Q-22 -28 -18 -24 L-8 -16 Q1 -19 10 -15 L20 -25 Q24 -28 24 -23 L21 -5 Q27 3 21 12 Q16 19 1 19 Q-15 19 -21 12 Q-27 6 -19 -5Z'
  paint(head, cat.fur, ink)
  ctx.save()
  ctx.clip(new Path2D(head))
  if (coat !== 5) {
    paint('M-29 -30 H29 V-4 Q21 -8 16 -2 Q10 1 6 -9 Q0 -6 -5 -10 Q-10 3 -23 -3Z', cat.patch)
    if (coat === 1) paint('M-30 -30 H-4 Q-4 -9 -17 -2 L-30 -3Z', cat.stripe)
    if (coat === 0 || coat === 3) {
      paint('M-7 -23 Q-5 -18 -4 -13 M0 -23 Q1 -17 1 -12 M7 -23 Q6 -17 7 -13', undefined, cat.stripe, 2)
    }
  }
  paint('M-20 -21 L-12 -13 L-18 -10Z M21 -21 L17 -10 L12 -13Z', '#eaa0a7')
  ctx.restore()
  paint(head, undefined, ink)
  dot(-14, 9, 4, 2.5, '#edabae')
  dot(14, 9, 4, 2.5, '#edabae')
  const eyes = coat === 5 ? '#302735' : '#3b2e37'
  dot(-8, 4, 2.35, 3, eyes)
  dot(8, 4, 2.35, 3, eyes)
  dot(-8.5, 3.1, .65, .65, '#fff8ee')
  dot(7.5, 3.1, .65, .65, '#fff8ee')
  paint('M-2 7 Q0 6 2 7 L0 9Z', '#a46b78')
  paint('M0 9 Q-1 12 -4 10 M0 9 Q1 12 4 10', undefined, ink, .9)
  paint('M-17 6 L-25 3 M-17 9 L-26 9 M17 6 L25 3 M17 9 L26 9', undefined, ink, .85)
  ctx.restore()
}
