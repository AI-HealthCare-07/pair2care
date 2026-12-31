// frontend/src/components/home/drawDuo.ts
// 토닥이와 말랑이가 함께 나오는 장면 한 컷. 12/30 확정 시안(Todak-rest.html)의 그림과 좌표를 그대로 옮김
// 좋음 : 둘이 폴짝, 보통 : 손 인사, 나쁨 : 이불을 덮어 주고 옆에 기대 쉼
import type { ConditionValue } from '../../api/healthLogs'

export const DUO_WIDTH = 960
export const DUO_HEIGHT = 600
export const DUO_IMAGES = ['/todak-body.webp', '/todak-arm.webp', '/mallangi.webp'] as const

const INK = '#16245b'
const CELL = 280 // mallangi.webp 한 칸. 가로는 좋음, 보통, 나쁨, 세로는 몸, 팔다리
const { sin, abs, PI } = Math
const clamp = (x: number) => Math.min(1, Math.max(0, x))
const ease = (x: number) => clamp(x) ** 2 * (3 - 2 * clamp(x))

/** t : 시안 기준 초 */
export function drawDuo(c: CanvasRenderingContext2D, [body, arm, plush]: HTMLImageElement[], value: ConditionValue, t: number) {
  const isGood = value === 2
  const isOkay = value === 1
  const isBad = value === 0
  const column = 2 - value

  const save = (x: number, y: number, angle = 0, scale = 1) => {
    c.save()
    c.translate(x, y)
    c.rotate(angle)
    c.scale(scale, scale)
  }
  const fill = (d: string, color: string | CanvasGradient) => {
    c.fillStyle = color
    c.fill(new Path2D(d))
  }
  const line = (d: string, color: string, width: number) => {
    c.strokeStyle = color
    c.lineWidth = width
    c.stroke(new Path2D(d))
  }
  const ellipse = (x: number, y: number, rx: number, ry: number, color: string | CanvasGradient) => {
    c.beginPath()
    c.ellipse(x, y, rx, ry, 0, 0, 2 * PI)
    c.fillStyle = color
    c.fill()
  }
  const star = (x: number, y: number, size: number, color: string) => {
    save(x, y, 0, size)
    fill('M0 -1Q.13 -.12 1 0Q.13 .12 0 1Q-.13 .12 -1 0Q-.13 -.12 0 -1', color)
    c.restore()
  }
  const ball = (x: number, y: number, w: number, h: number, angle = 0) => {
    save(x, y, angle)
    c.drawImage(plush, column * CELL, w < 20 ? CELL : 0, CELL, CELL, -w * 0.597, -h * 0.53, w * 1.194, h * 1.06)
    c.restore()
  }
  const blush = (x: number, y: number) => {
    save(x, y)
    c.scale(1, 0.63)
    const color = c.createRadialGradient(0, 0, 0, 0, 0, 3.8)
    color.addColorStop(0, '#ff9590')
    color.addColorStop(1, '#ff9a9000')
    ellipse(0, 0, 4, 4, color)
    c.restore()
  }

  c.setTransform(1, 0, 0, 1, 0, 0)
  c.clearRect(0, 0, DUO_WIDTH, DUO_HEIGHT)
  c.setTransform(2, 0, 0, 2, -140, -60)
  c.lineCap = c.lineJoin = 'round'

  // 움직임 값
  const walk = ease((t - 0.7) / 1.35) // 나쁨 : 토닥이가 이불을 들고 걸어옴
  const cover = ease((t - 2.18) / 1.15) // 이불을 덮어 줌
  const close = isBad ? ease((t - 3.28) / 1.18) : 0 // 옆에 기대고 호흡이 맞음
  const breath = 2 * sin(t * 4) * (1 - close) + close * 2.2 * sin((t - 4.46) * 3)
  const jump = (delay: number) => {
    const r = (clamp((t - delay) / 1.32) * 2) % 1
    return isGood ? 4 * r * (1 - r) : 0
  }
  const mallangiJump = jump(0.45)
  const todakJump = jump(0.65)
  const wave = (delay: number) =>
    isOkay ? ease((t - delay) / 0.22) * (1 - ease((t - delay - 1.1) / 0.3)) * (-2 + 0.47 * sin((t - delay) * 13)) : 0
  const x = isBad ? -108 + 310 * walk : 182
  const y = 300 - (isBad ? abs(sin(walk * 4 * PI)) * 13 : todakJump * 61) + breath

  // 바닥 그림자
  ellipse(302, 308, 245, 23, '#f3f4ff')
  ellipse(375, 309, 121, 12, '#e3e5fa')
  ellipse(x + close * 19, 305, 72 - 20 * todakJump, 9, '#dfe5ff')

  // 토닥이
  const scoot = isBad ? ease((t - 3.18) / 0.66) : 0
  const lean = isBad ? 0.055 * walk + close * (0.5 + 0.012 * sin(t * 3)) : 0.07 * sin(5 * t)
  save(x + 24 * scoot - 12 * close, y - 5 * sin(PI * scoot) - 6 * close, lean, ease((t - (isBad ? 0 : 0.22)) / 0.32))
  c.scale(-0.52, 0.52)
  c.drawImage(body, -160, -380, 320, 380)
  if (!isBad) {
    save(-132, -105, isOkay ? -0.42 - wave(0.6) * 0.51 : -0.38 + todakJump * 0.84)
    c.drawImage(arm, -66, -276, 320, 380)
    c.restore()
  }
  c.restore()

  // 말랑이
  save(378, 307 - mallangiJump * 68, 0, ease(t / 0.3))
  c.scale(5, 5)
  c.translate(-24, -42)
  if (isBad) {
    c.translate(0, 42)
    c.scale(1, 1 - (close * breath) / 134)
    c.translate(0, -42)
    ball(7, 39, 12, 6, -0.16)
    ball(41, 39, 12, 6, 0.16)
    ball(24, 30, 31, 23)

    // 찡그린 표정이 천천히 풀림
    const tight = 1 - ease((t - 3.9) / 0.73)
    const smile = ease((t - 4.42) / 0.75)
    for (const side of [-1, 1]) {
      save(24, 0)
      c.scale(side, 1)
      line(`M11 ${31.6 - 2.2 * tight}Q${8 + 2 * tight} ${34.3 - 4 * tight} 5 32.1Q8 34.3 11 ${31.6 + 3 * tight}`, INK, 1.54 + 0.48 * tight)
      c.restore()
    }
    const lip = 35.8 + 0.65 * tight - 0.8 * smile
    line(`M20.8 ${lip}Q24 ${lip - 3.8 * tight + 2.55 * smile} 27.2 ${lip}`, INK, 1.36)
    blush(11.6, 35.4)
    blush(36.4, 35.4)
    const smoke = (t % 1.45) / 1.45
    save(39 - 3 * smoke, 21 - 12 * smoke)
    c.globalAlpha = (1 - ease((t - 2) / 0.6)) * (1 - smoke)
    line('M0 0Q7 -2 3 -6T6 -12', '#9681dc', 2)
    c.restore()
  } else if (isGood) {
    c.translate(0, 5)
    ball(10, 31, 7, 10, 0.74)
    ball(35, 29, 7, 11, -1)
    ball(7, 18, 7, 14, -0.85)
    ball(39, 16, 7, 14, 0.63)
    ball(23.5, 19, 32, 30)
    blush(11, 21)
    blush(36, 19)
    line('M13 17Q16 11 19 16M27 15Q29 9 33 14', INK, 2.05)
    fill('M18 21L29 19C29 30 20 31 18 21', INK)
    fill('M21 26Q24 23 27 25Q24 29 21 26', '#ff8796')
    star(5, 4, 4 + mallangiJump, '#ffb224')
  } else {
    c.translate(0, -1 + breath / 4)
    ball(15, 40, 10, 7)
    ball(33, 40, 10, 7)
    save(10, 24, -wave(0.36))
    ball(-3, 4, 7, 14, 0.6)
    c.restore()
    ball(41, 28, 7, 14, -0.6)
    ball(24, 24, 34, 34)
    blush(11.5, 28)
    blush(36.5, 28)
    for (const eye of [16, 32]) {
      ellipse(eye, 23, 2.1, 3.15, INK)
      ellipse(eye - 0.6, 21.65, 0.74, 0.83, '#fff')
      ellipse(eye + 0.87, 23.6, 0.32, 0.34, '#fff')
    }
    line('M20 28Q24 32 28 28', INK, 1.85)
  }
  c.restore()

  if (isBad) {
    // 이불과 이불을 든 팔
    const lift = sin(PI * cover)
    save(x + 13 + 41 * cover + 30 * lift, 246 + 44 * cover - 52 * lift + breath * cover, 0.16 * lift)
    c.scale((83 + 195 * cover) / 280, (59 - 16 * cover + 44 * lift) / 60)
    const quilt = 'M6 8Q8 -3 28 0Q136 9 252 0Q270 -2 275 12L286 46Q287 60 261 60H12Q-10 60 -5 44Z'
    const blue = c.createLinearGradient(0, 0, 0, 60)
    blue.addColorStop(0, '#9ad9fe')
    blue.addColorStop(1, '#5085ed')
    fill(quilt, blue)
    c.clip(new Path2D(quilt))
    for (let i = 0; i < 7; i++) star(20 + i * 40, i % 2 ? 42 : 30, 8, i % 2 ? '#ffea9c' : '#fff')
    line('M0 6Q140 16 280 5', '#d7f4ff', 16)
    c.restore()

    const up = ease((t - 3.05) / 0.77)
    save(x + 61 - 12 * up, y - 47 + 4 * up, 0.76 + 0.33 * cover - 0.74 * lift + 0.42 * up)
    c.globalAlpha = 1 - ease((t - 3.24) / 0.42)
    c.scale(-0.52, 0.52)
    c.drawImage(arm, -66, -276, 320, 380)
    c.restore()
  }

  const heart = clamp((t - (isBad ? 5 : 1.62)) / 0.48)
  if (heart > 0) {
    save(isBad ? 355 : 286, 108 - 24 * heart, 0, heart * (1 + 0.08 * sin(t * 10)))
    fill('M0 14C-39 -8 -12 -25 0 -10C12 -25 39 -8 0 14', '#ff7999')
    c.restore()
  }
}
