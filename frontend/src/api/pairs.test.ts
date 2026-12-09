import { describe, expect, it } from 'vitest'
import { ApiError } from './client'
import { isFinalAcceptError } from './pairs'

describe('isFinalAcceptError (수락 연타 막기)', () => {
  it('다시 눌러도 같은 실패면 true : 내 초대 400, 없음 404, 이미 사용 409, 만료 410', () => {
    for (const status of [400, 404, 409, 410]) expect(isFinalAcceptError(new ApiError(status, 'x'))).toBe(true)
  })

  it('네트워크, 레이트 리미트 429, 서버 오류는 다시 누를 수 있게 false', () => {
    for (const status of [0, 429, 500, 502]) expect(isFinalAcceptError(new ApiError(status, 'x'))).toBe(false)
    expect(isFinalAcceptError(new Error('x'))).toBe(false)
  })
})
