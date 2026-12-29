import { describe, expect, it } from 'vitest'
import { moveIndex } from './selectKeys'

describe('moveIndex', () => {
  it('위아래 화살표는 한 줄씩, 끝에서 멈춤', () => {
    expect(moveIndex('ArrowDown', 0, 3)).toBe(1)
    expect(moveIndex('ArrowDown', 2, 3)).toBe(2)
    expect(moveIndex('ArrowUp', 0, 3)).toBe(0)
  })

  it('아직 아무 줄도 아니면(-1) 아래 화살표로 첫 줄', () => {
    expect(moveIndex('ArrowDown', -1, 3)).toBe(0)
  })

  it('PageUp, PageDown은 6줄씩, Home, End는 처음과 끝', () => {
    expect(moveIndex('PageDown', 0, 93)).toBe(6)
    expect(moveIndex('PageUp', 3, 93)).toBe(0)
    expect(moveIndex('Home', 50, 93)).toBe(0)
    expect(moveIndex('End', 0, 93)).toBe(92)
  })

  it('모르는 키나 빈 목록은 null', () => {
    expect(moveIndex('a', 0, 3)).toBeNull()
    expect(moveIndex('ArrowDown', 0, 0)).toBeNull()
  })
})
