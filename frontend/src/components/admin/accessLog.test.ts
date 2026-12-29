import { describe, expect, it } from 'vitest'
import { EMPTY_LOG_FORM, resultOf, toLogQuery } from './accessLog'

describe('접속기록 조건', () => {
  it('빈 칸은 보내지 않음', () => {
    expect(toLogQuery(EMPTY_LOG_FORM)).toEqual({ query: {} })
    expect(toLogQuery({ userId: ' 41 ', from: '2026-12-01', to: '2026-12-01' })).toEqual({
      query: { user_id: 41, date_from: '2026-12-01', date_to: '2026-12-01' },
    })
  })
  it('번호가 아니거나 날짜 순서가 틀리면 안내', () => {
    for (const userId of ['0', '-1', '4a', '99999999999999999999'])
      expect(toLogQuery({ ...EMPTY_LOG_FORM, userId })).toMatchObject({ field: 'userId' })
    expect(toLogQuery({ userId: '', from: '2026-12-02', to: '2026-12-01' })).toMatchObject({ field: 'date' })
  })
})

it('결과 코드를 글자로도 구분', () => {
  expect([200, 403, 503, null].map((status) => resultOf(status).text)).toEqual([
    '성공 200',
    '거절 403',
    '오류 503',
    '결과 모름',
  ])
})
