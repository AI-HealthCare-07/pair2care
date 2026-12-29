import { describe, expect, it } from 'vitest'
import { nextPhotoState } from './mealPhotoSrc'

const URL_A = 'https://r2.example/meals/1/a.jpg?X-Amz-Signature=aaa'
const URL_B = 'https://r2.example/meals/1/a.jpg?X-Amz-Signature=bbb' // 같은 사진, 다시 서명한 주소

describe('nextPhotoState (서명 URL이 조회마다 바뀌어도 사진을 다시 받지 않음, #265)', () => {
  it('잘 보이는 중이면 주소가 달라져도 그대로 (10초 예비 조회 때 깜빡임 방지)', () => {
    const state = { shown: URL_A, broken: false }
    expect(nextPhotoState(state, URL_B)).toBe(state)
  })

  it('못 불러온 뒤(10분 지남) 새 주소가 오면 바꾸고 다시 시도', () => {
    expect(nextPhotoState({ shown: URL_A, broken: true }, URL_B)).toEqual({ shown: URL_B, broken: false })
  })

  it('처음에 주소가 비어 있었으면 새 주소로', () => {
    expect(nextPhotoState({ shown: '', broken: false }, URL_A)).toEqual({ shown: URL_A, broken: false })
  })

  it('같은 주소이거나 새 주소가 비면 그대로', () => {
    const state = { shown: URL_A, broken: true }
    expect(nextPhotoState(state, URL_A)).toBe(state)
    expect(nextPhotoState(state, '')).toBe(state)
  })
})
