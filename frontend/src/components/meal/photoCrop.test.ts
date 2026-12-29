import { describe, expect, it } from 'vitest'
import { cropSize, FULL_BOX, isFullBox, minRatio, moveBox, resizeBox } from './photoCrop'

const BOX = { x: 0.25, y: 0.25, w: 0.5, h: 0.5 }

describe('photoCrop', () => {
  it('네모를 옮겨도 사진 밖으로 나가지 않음', () => {
    expect(moveBox(BOX, 9, -9)).toEqual({ x: 0.5, y: 0, w: 0.5, h: 0.5 })
    expect(moveBox(FULL_BOX, 0.3, 0.3)).toEqual(FULL_BOX)
  })

  it('잡은 모서리만 움직이고 맞은편은 그대로', () => {
    expect(resizeBox(BOX, 'tl', 0.25, -0.25, 0.1, 0.1)).toEqual({ x: 0.5, y: 0, w: 0.25, h: 0.75 })
    expect(resizeBox(BOX, 'br', 0.25, -0.25, 0.1, 0.1)).toEqual({ x: 0.25, y: 0.25, w: 0.75, h: 0.25 })
  })

  it('최소 크기보다 작아지거나 사진 밖으로 커지지 않음', () => {
    expect(resizeBox(BOX, 'br', -9, 9, 0.25, 0.25)).toEqual({ x: 0.25, y: 0.25, w: 0.25, h: 0.75 })
    expect(resizeBox(BOX, 'tl', 9, -9, 0.25, 0.25)).toEqual({ x: 0.5, y: 0, w: 0.25, h: 0.75 })
  })

  it('작은 원본은 서버 최소 224px 아래로 못 줄임', () => {
    expect(minRatio(448, 320)).toBe(0.5)
    expect(minRatio(200, 320)).toBe(1)
    expect(minRatio(4000, 320)).toBe(0.2)
  })

  it('자른 크기는 긴 변 2048px까지, 짧은 변은 224px 아래로 안 줄임', () => {
    expect(cropSize(BOX, 4000, 3000)).toEqual({ sx: 1000, sy: 750, sw: 2000, sh: 1500, width: 2000, height: 1500 })
    expect(cropSize(FULL_BOX, 8192, 4096)).toMatchObject({ width: 2048, height: 1024 })
    expect(cropSize(FULL_BOX, 8000, 400).height).toBe(224)
  })

  it('거의 전체면 원본 그대로', () => {
    expect(isFullBox({ x: 0.01, y: 0, w: 0.99, h: 1 })).toBe(true)
    expect(isFullBox(BOX)).toBe(false)
  })
})
