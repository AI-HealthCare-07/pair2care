import { describe, expect, it } from 'vitest'
import { dateText, dateTimeText, EMPTY_FORM, toQuery } from './adminMember'

describe('toQuery (14-7, 14-8 조건)', () => {
  it('빈 조건이면 일반 회원 전체', () => {
    expect(toQuery(EMPTY_FORM)).toEqual({ query: { kind: 'MEMBER' } })
  })
  it('닉네임이나 회원 번호 중 고른 것만 보냄', () => {
    expect(toQuery({ ...EMPTY_FORM, text: ' 걷기 ' })).toEqual({ query: { kind: 'MEMBER', nickname: '걷기' } })
    expect(toQuery({ ...EMPTY_FORM, by: 'member_id', text: '41', kind: 'TEST' })).toEqual({
      query: { kind: 'TEST', member_id: 41 },
    })
  })
  it('번호가 아니거나 날짜가 거꾸로면 그 칸을 알려 줌', () => {
    for (const text of ['0', '-1', '1.5', '일번', '99999999999999999999'])
      expect(toQuery({ ...EMPTY_FORM, by: 'member_id', text })).toMatchObject({ field: 'text' })
    expect(toQuery({ ...EMPTY_FORM, from: '2026-12-02', to: '2026-12-01' })).toMatchObject({ field: 'date' })
    expect(toQuery({ ...EMPTY_FORM, from: '2026-12-01', to: '2026-12-01' })).toEqual({
      query: { kind: 'MEMBER', joined_from: '2026-12-01', joined_to: '2026-12-01' },
    })
  })
})

describe('한국 시간 표시', () => {
  it('UTC로는 전날이어도 한국 날짜', () => {
    expect(dateText('2026-12-21T15:30:00Z')).toBe('2026. 12. 22.')
    expect(dateTimeText('2026-12-21T15:30:00Z')).toContain('12:30')
  })
  it('값이 없으면 기록 없음', () => {
    expect(dateText(null)).toBe('기록 없음')
  })
})
