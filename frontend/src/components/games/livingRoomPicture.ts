type Point = [number, number]
type Palette = [top: string, front: string, side: string]

export const width = 400
export const height = 270

const details = [
  { x: 113, y: 147, label: '분홍색 쿠션', alternate: '보라색 쿠션' },
  { x: 183, y: 150, label: '목줄을 한 고양이', alternate: '목줄이 없는 고양이' },
  { x: 251, y: 178, label: '찻잔 손잡이가 오른쪽', alternate: '찻잔 손잡이가 왼쪽' },
  { x: 313, y: 123, label: '책 두 권', alternate: '책 세 권' },
  { x: 123, y: 205, label: '줄무늬 공', alternate: '점무늬 공' },
  { x: 282, y: 55, label: '오른쪽을 가리키는 시계', alternate: '왼쪽을 가리키는 시계' },
  { x: 252, y: 97, label: '분홍색 장난감', alternate: '초록색 장난감' },
  { x: 243, y: 44, label: '잎이 하나인 액자', alternate: '잎이 두 개인 액자' },
  { x: 64, y: 90, label: '끈이 있는 커튼', alternate: '끈이 없는 커튼' },
  { x: 325, y: 177, label: '비어 있는 바구니', alternate: '담요가 든 바구니' },
]

export const livingRoomName = '고양이의 햇살 거실'

export function roomDetails(round: number) {
  return Array.from({ length: 5 }, (_, slot) => {
    const id = (round * 3 + slot) % details.length
    return { id, ...details[id] }
  })
}

export function drawLivingRoom(ctx: CanvasRenderingContext2D, changed: boolean, level: number, round: number) {
  const active = changed ? new Set(roomDetails(round).map(({ id }) => id)) : new Set<number>()
  const paint = (path: string, fill: string | CanvasGradient, stroke?: string, lineWidth = 1) => {
    const shape = new Path2D(path)
    ctx.fillStyle = fill
    ctx.fill(shape)
    if (stroke) {
      ctx.strokeStyle = stroke
      ctx.lineWidth = lineWidth
      ctx.stroke(shape)
    }
  }

  function shade(x0: number, y0: number, x1: number, y1: number, light: string, dark: string) {
    const gradient = ctx.createLinearGradient(x0, y0, x1, y1)
    gradient.addColorStop(0, light)
    gradient.addColorStop(1, dark)
    return gradient
  }

  function shadow(x: number, y: number, width: number, height: number, color: string) {
    ctx.save()
    ctx.translate(x, y)
    ctx.scale(width, height)
    const gradient = ctx.createRadialGradient(0, 0, 0, 0, 0, 1)
    gradient.addColorStop(0, color)
    gradient.addColorStop(1, '#64483b00')
    ctx.fillStyle = gradient
    ctx.fillRect(-1, -1, 2, 2)
    ctx.restore()
  }

  function polygon(fill: string, ...points: Point[]) {
    ctx.beginPath()
    points.forEach(([x, y], index) => index ? ctx.lineTo(x, y) : ctx.moveTo(x, y))
    ctx.closePath()
    ctx.fillStyle = fill
    ctx.fill()
  }

  function line(color: string, width: number, ...points: Point[]) {
    ctx.beginPath()
    points.forEach(([x, y], index) => index ? ctx.lineTo(x, y) : ctx.moveTo(x, y))
    ctx.strokeStyle = color
    ctx.lineWidth = width
    ctx.stroke()
  }

  function oval(x: number, y: number, width: number, height: number, fill: string) {
    ctx.beginPath()
    ctx.ellipse(x, y, width, height, 0, 0, Math.PI * 2)
    ctx.fillStyle = fill
    ctx.fill()
  }

  function block(x: number, y: number, w: number, d: number, h: number, colors: Palette) {
    const a: Point = [x, y - h]
    const b: Point = [x + w, y - h + w * .36]
    const c: Point = [x + w - d, y - h + (w + d) * .36]
    const e: Point = [x - d, y - h + d * .36]
    polygon(colors[1], e, c, [c[0], c[1] + h], [e[0], e[1] + h])
    polygon(colors[2], b, c, [c[0], c[1] + h], [b[0], b[1] + h])
    polygon(colors[0], a, b, c, e)
  }

  function plant(x: number, y: number, size: number) {
    ctx.save()
    ctx.translate(x, y)
    ctx.scale(size, size)
    oval(2, 4, 15, 5, '#54423626')
    paint('M-11 -10 L-8 3 Q0 9 8 3 L11 -10Z', '#c87e62')
    oval(0, -10, 11, 4, '#e4a283')
    oval(0, -10, 8, 2, '#775744')
    line('#608468', 1.4, [0, -9], [-2, -30])
    paint('M-1 -13 Q-19 -14 -16 -26 Q-4 -26 -1 -13Z', '#7caa7a')
    paint('M-2 -20 Q-14 -31 -6 -36 Q2 -36 -2 -20Z', '#9abe83')
    paint('M1 -15 Q3 -31 15 -30 Q16 -19 1 -15Z', '#58896f')
    ctx.restore()
  }

  const glow = shade(60, 14, 302, 271, '#f5eee5', '#e7d6c6')
  ctx.fillStyle = glow
  ctx.fillRect(0, 0, 400, 270)
  ctx.lineJoin = 'round'
  ctx.lineCap = 'round'

  // The floor and walls share the same vanishing directions.
  shadow(204, 225, 185, 41, '#77554754')
  polygon('#c48d72', [32, 155], [207, 92], [373, 152], [373, 160], [190, 247], [32, 168])
  polygon('#d7a284', [32, 155], [190, 235], [190, 247], [32, 168])
  polygon('#b97f67', [190, 235], [373, 152], [373, 160], [190, 247])
  polygon('#edc69f', [32, 155], [207, 92], [373, 152], [190, 235])
  ctx.save()
  const floor = new Path2D('M32 155 L207 92 L373 152 L190 235Z')
  ctx.clip(floor)
  for (let x = -42; x < 385; x += 16) {
    line('#bc8a664d', .8, [x, 132], [x + 211, 239])
    line('#fff2d064', .8, [x + 1, 132], [x + 212, 239])
  }
  for (let i = 0; i < 25; i++) {
    const x = 37 + (i * 73) % 318
    const y = 144 + (i * 37) % 85
    line('#c68f6d38', .65, [x, y], [x + 5 + i % 8, y + 3 + i % 3])
  }
  ctx.restore()

  paint('M32 55 L207 4 L207 92 L32 155Z', shade(34, 72, 195, 130, '#fff4df', '#ead5bb'))
  paint('M207 4 L373 58 L373 152 L207 92Z', shade(218, 68, 362, 122, '#d6bca7', '#f1ddc6'))
  line('#fff8e5', 2, [33, 55], [207, 4], [373, 58])
  line('#eacfb4', 1.25, [33, 58], [33, 147])
  polygon('#e4b797', [32, 148], [207, 87], [373, 145], [373, 152], [207, 92], [32, 155])
  line('#f9e6ca', 1.6, [32, 54], [207, 4], [373, 58])
  line('#c99a80', .7, [207, 5], [207, 88])

  // Inset window and soft light across the wooden floor.
  polygon('#cda488', [62, 65], [146, 40], [146, 103], [62, 131])
  polygon('#fcf0d6', [66, 65], [143, 42], [143, 99], [66, 124])
  polygon('#add2d2', [72, 69], [136, 49], [136, 96], [72, 117])
  polygon('#cddbaa', [72, 104], [87, 87], [105, 96], [122, 76], [136, 83], [136, 96], [72, 117])
  line('#fff3df', 3, [104, 60], [104, 107])
  line('#fff3df', 3, [72, 94], [136, 74])
  polygon('#f5d9b5', [60, 127], [145, 100], [151, 103], [66, 132])
  // Folded linen curtains and brass fixtures.
  line('#977762', 1.5, [56, 63], [151, 34])
  oval(55, 63, 2, 2, '#9b7457')
  oval(152, 34, 2, 2, '#9b7457')
  paint('M58 63 L77 57 Q75 76 70 88 Q70 106 75 122 L55 130 Q58 108 59 89Z',
    shade(55, 83, 77, 96, '#d7ac9f', '#f2d3b9'), '#b99384', .65)
  paint('M134 40 L149 35 Q149 56 144 71 Q145 89 151 102 L132 109 Q136 92 136 73Z',
    shade(132, 65, 151, 77, '#cb9d91', '#f0c9b2'), '#b59082', .65)
  line('#f8dfc6', 1, [62, 64], [64, 85], [61, 120])
  line('#f8dfc6', 1, [143, 40], [142, 67], [146, 99])
  if (!active.has(8)) line('#ab806e', 1.25, [58, 92], [70, 88])
  line('#ab806e', 1.25, [135, 75], [145, 71])
  polygon('#fff5ce6e', [72, 124], [138, 103], [271, 179], [200, 213])
  polygon('#fff5cf4d', [140, 105], [149, 105], [288, 172], [276, 177])
  line('#fff8de76', 3, [151, 165], [225, 141])

  // Framed art, a clock and books make the walls feel inhabited.
  polygon('#b98570', [228, 24], [260, 34], [260, 60], [228, 50])
  polygon('#fff1dc', [231, 28], [256, 36], [256, 55], [231, 47])
  paint('M235 46 Q240 32 249 39 Q250 45 242 49Z', '#b0b58a')
  if (active.has(7)) paint('M245 48 Q251 42 253 47 Q252 52 248 52Z', '#7f9a77')
  oval(282, 55, 9, 10, '#bc8e72')
  oval(282, 55, 7, 8, '#faecd7')
  line('#715d51', .9, [282, 51], [282, 55], [active.has(5) ? 278 : 286, 56])
  polygon('#d9ad90', [303, 65], [349, 80], [342, 85], [296, 70])
  polygon('#b68067', [296, 70], [342, 85], [342, 88], [296, 73])
  block(318, 64, 8, 7, 13, ['#efc98a', '#bf835d', '#ae7659'])
  block(327, 67, 8, 7, 11, ['#a7b7a0', '#889b8a', '#717e78'])
  plant(339, 78, .36)

  // A rope-wrapped cat tree gives the room a second layer of furniture.
  oval(240, 141, 34, 9, '#73544922')
  block(239, 128, 28, 20, 4, ['#c3ae99', '#a98c78', '#947565'])
  block(244, 133, 7, 6, 58, ['#e3ba88', '#cba479', '#b68863'])
  block(225, 129, 6, 5, 31, ['#e5bf8b', '#cba479', '#b68863'])
  for (let y = 83; y < 131; y += 3) line('#a779595e', .75, [239, y], [246, y + 2])
  for (let y = 103; y < 126; y += 3) line('#a779595e', .75, [221, y], [227, y + 2])
  block(222, 98, 22, 13, 5, ['#cb9d96', '#aa7a76', '#956561'])
  block(243, 75, 24, 16, 5, ['#d7aaa1', '#b58782', '#a67472'])
  paint('M249 73 Q253 62 261 69 L268 74 L260 79Z', '#f0cbb2')
  line('#a67b6b', .9, [253, 79], [253, 94])
  oval(253, 97, 3, 3.8, active.has(6) ? '#829c82' : '#b87b83')
  oval(231, 143, 4, 2.8, '#d8aa83')
  oval(227, 143, 2.8, 2.1, '#d8aa83')

  // Rug and woven border.
  paint('M152 155 Q182 144 211 151 L294 182 Q309 189 294 199 L221 226 Q204 233 184 225 L102 193 Q88 187 102 178Z', '#b6989c')
  paint('M154 154 Q184 144 211 150 L292 180 Q306 186 292 196 L220 222 Q204 230 185 222 L105 191 Q93 185 106 178Z', '#d9b4b5')
  paint('M157 158 L207 155 L287 185 L216 217 L191 217 L106 184Z', '#e8c4bf', '#f6ded2', 1)
  for (let i = 0; i < 12; i++) {
    line('#bc989d', 1, [121 + i * 6, 199 + i * 2.3], [117 + i * 6, 201 + i * 2.3])
  }
  for (let i = 0; i < 6; i++) {
    const x = 152 + i * 17
    const y = 180 + i * 4
    polygon('#f1d9d1', [x - 6, y], [x, y - 3], [x + 6, y], [x, y + 3])
  }

  // Shelves with beveled edges and a recessed shadow behind the books.
  shadow(330, 150, 42, 16, '#5d45385c')
  paint('M293 116 L328 128 L328 151 L293 139Z', shade(294, 119, 327, 146, '#be926f', '#987257'))
  paint('M328 128 L356 118 L356 141 L328 151Z', shade(329, 123, 357, 145, '#ab7b60', '#8a604f'))
  paint('M294 118 L326 129 L326 148 L294 137Z', '#866454')
  paint('M296 119 L324 129 L324 145 L296 135Z', '#6e554d')
  for (let i = 0; i < 6; i++) {
    const colors = ['#d2ab82', '#a77483', '#a8ada2', '#e1bb78', '#859f8e', '#a394ab']
    const x = 297 + i * 4.2
    const y = 122 + i * 1.45 + (i % 2) * 2
    paint(`M${x} ${y} l3.2 1.1 v11 l-3.2 -1.1Z`, colors[i])
    line('#f9ead253', .6, [x, y + 2], [x + 3, y + 3])
  }
  paint('M291 115 L324 104 L357 115 L327 129Z', shade(293, 105, 354, 128, '#fbe0b2', '#d4a47e'))
  paint('M291 115 L327 129 L327 132 L291 119Z', '#b98567')
  paint('M327 129 L357 115 L357 118 L327 132Z', '#9e705b')
  line('#ffe6bc', .8, [292, 115], [326, 128], [356, 115])
  block(315, 120, 15, 11, 3, ['#c3c09c', '#a49c79', '#907e69'])
  block(315, 117, 13, 10, 3, ['#d39182', '#ad6e68', '#905954'])
  if (active.has(3)) block(315, 114, 12, 9, level > 3 ? 2 : 3, ['#e3b789', '#c09273', '#a47864'])
  plant(343, 126, .52)

  // Upholstery follows rounded contours, with seams and soft contact shadows.
  shadow(151, 169, 76, 18, '#6d534d67')
  paint('M91 150 Q91 142 102 140 L194 165 Q203 168 204 178 L198 184 Q191 188 181 185 L99 161 Q91 158 91 150Z',
    shade(98, 143, 196, 184, '#a4ada0', '#818a80'))
  paint('M115 122 Q119 117 127 119 L205 147 Q212 151 211 158 L208 168 L117 141 Q109 138 110 133Z',
    shade(117, 120, 181, 170, '#c3cabe', '#8f9b92'))
  paint('M118 125 Q122 122 128 124 L198 149 Q202 151 202 158 L199 161 L121 135 Q115 133 118 125Z',
    shade(119, 124, 181, 159, '#d2d6c5', '#a8b3aa'), '#a3aea3', .6)
  paint('M106 144 Q112 138 120 140 L162 154 L155 164 Q152 169 145 167 L107 155 Q101 152 106 144Z',
    shade(109, 143, 153, 168, '#d9dcca', '#a7b4a5'), '#9daa9e', .7)
  paint('M159 154 Q161 153 170 156 L198 166 Q204 168 197 175 L191 178 L151 166Z',
    shade(161, 155, 195, 175, '#d4d8c5', '#a1afa3'), '#9eaaa0', .7)
  paint('M94 141 Q99 132 106 132 Q112 133 114 138 L112 151 Q109 156 103 156 L94 153 Q89 150 94 141Z',
    shade(94, 138, 110, 157, '#c9cebe', '#969f94'), '#9aa49a', .65)
  paint('M183 172 Q189 165 199 162 Q208 160 211 165 L208 178 Q204 183 199 185 L186 183 Q179 180 183 172Z',
    shade(185, 169, 208, 184, '#c7cebf', '#909f94'), '#a2afa4', .65)
  line('#eeefda', .8, [100, 137], [106, 134], [111, 137])
  line('#ebeed8', .8, [185, 173], [196, 167], [205, 166])
  line('#e3e8d5', .65, [111, 149], [143, 160], [149, 162])
  shadow(127, 152, 20, 6, '#65564858')
  shadow(180, 157, 18, 6, '#65564852')
  const pillow = active.has(0) ? ['#9688ae', '#a48da8', '#ab90a5', '#b294a1', '#bc96a2'][level - 1] : '#c899a0'
  paint('M103 142 Q111 137 120 142 L124 152 Q121 158 107 155Z', pillow, '#8f7480', .9)
  line('#fff4e5ae', .7, [105, 143], [119, 145], [121, 152])
  paint('M140 141 Q149 135 158 142 L160 153 Q154 158 142 152Z', '#e6bd82', '#aa8d69', .8)
  for (let i = 0; i < 3; i++) line('#f6ddaf', .8, [144 + i * 4, 142], [144 + i * 4, 152])
  paint('M171 147 Q163 141 159 146 Q157 152 170 156', '#e6a45d', '#926e56', 1.2)
  paint('M170 153 Q174 146 179 147 Q186 147 189 154 Q191 160 179 160 Q169 161 170 153Z', '#f4c486', '#906e56', .9)
  paint('M180 150 L179 142 L184 145 Q188 143 191 145 L195 142 L195 149 Q195 155 187 155 Q181 155 180 150Z', '#fff1d9', '#906e56', .8)
  oval(186, 149, .8, 1, '#59484a')
  oval(191, 149, .8, 1, '#59484a')
  if (!active.has(1)) line('#9c7d93', 1.35, [182, 154], [189, 156])

  // Coffee table, cup and a small vase.
  shadow(253, 204, 39, 11, '#684d4162')
  line('#896750', 3, [225, 183], [224, 199])
  line('#896750', 3, [273, 183], [275, 197])
  line('#896750', 3, [251, 191], [249, 205])
  oval(250, 185, 34, 11, '#b47e61')
  oval(250, 181, 34, 11, '#e6b88b')
  paint('M219 181 C219 169 280 169 281 181 C281 192 219 192 219 181Z',
    shade(228, 174, 273, 191, '#f6dbad', '#d9aa82'))
  for (let i = 0; i < 3; i++) {
    line('#b8896942', .55, [225 + i * 4, 181 + i * 2], [248, 182 + i * 2], [269 - i * 3, 180 + i * 2])
  }
  oval(249, 180, 9, 3.1, '#f4ead6')
  oval(active.has(2) ? 245 : 255, 176, 3.4, 2.6, '#fbf2db')
  oval(active.has(2) ? 245 : 255, 176, 1.8, 1.15, '#cea584')
  paint('M244 174 L255 174 L253 180 Q249 182 246 179Z', '#f8ead1')
  oval(249, 174, 5.4, 2.4, '#fff3df')
  oval(249, 174, 3.7, 1.45, '#a16c52')
  plant(265, 178, .37)

  // Foreground objects finish the scene.
  plant(62, 167, .9)
  oval(126, 211, 10, 3, '#74534330')
  oval(123, 205, 7, 6.5, '#a3adcc')
  oval(122, 203, 4, 3, '#c2cae3')
  if (active.has(4)) {
    oval(121, 204, 1, 1, '#727da5')
    oval(125, 206, 1, 1, '#727da5')
    oval(120, 208, .8, .8, '#727da5')
  } else {
    paint('M118 202 Q122 206 128 207 L127 209 Q121 208 117 204Z', '#7f8cb7')
  }
  oval(325, 181, 19, 7, '#86664f26')
  paint('M308 177 L314 187 Q326 191 338 185 L343 176Z', '#ba8f75')
  oval(325, 176, 17, 5.8, '#d6ae91')
  oval(325, 176, 13, 3.5, '#e9c8ac')
  if (active.has(9)) paint('M317 177 Q320 171 329 172 L335 176 Q332 180 323 180Z', '#a6b6a6')
  for (let i = 0; i < 7; i++) line('#e3b798', .7, [313 + i * 4, 180], [316 + i * 3, 186])
}
