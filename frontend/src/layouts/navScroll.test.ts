import { expect, it } from 'vitest'
import { navScrollAt, nextNavScroll } from './navScroll'

const MAX = 2000
/** 스크롤 위치를 차례로 지나간 뒤 숨었는지 */
const hiddenAfter = (from: number, ...path: number[]) => path.reduce((state, y) => nextNavScroll(state, y, MAX), navScrollAt(from)).hidden

it('내리면 숨고, 조금만 올리면 다시 보임', () => {
  expect(hiddenAfter(300, 310, 320, 330)).toBe(true)
  expect(hiddenAfter(300, 310, 320, 330, 500, 495)).toBe(true)
  expect(hiddenAfter(300, 310, 320, 330, 500, 495, 491)).toBe(false)
})

it('살짝 흔들린 정도로는 안 숨김', () => {
  expect(hiddenAfter(300, 310, 320, 305, 315, 320)).toBe(false)
})

it('맨 위와 맨 끝에서는 늘 보임 (아이폰이 끝에서 튕겨도)', () => {
  expect(hiddenAfter(0, 30, 55)).toBe(false)
  expect(hiddenAfter(300, 400, 500, 40, -20)).toBe(false)
  expect(hiddenAfter(1800, 1850, 1900, 1950, 2000, 2030)).toBe(false)
})

it('짧은 화면은 늘 보임', () => {
  expect([20, 60, 90].reduce((state, y) => nextNavScroll(state, y, 100), navScrollAt(0)).hidden).toBe(false)
})

it('화면이 한 번에 옮긴 것(뒤로 가기, 기록 카드로 가기)은 안 숨김', () => {
  expect(hiddenAfter(0, 900)).toBe(false)
  expect(hiddenAfter(0, 900, 930)).toBe(true)
})
