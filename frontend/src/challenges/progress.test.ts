import { describe, expect, it } from 'vitest'
import { memberSummary, slots, weekStartOf, weekdayOf } from './progress'

describe('weekStartOf', () => {
  it('주중 날짜는 그 주 월요일', () => {
    expect(weekStartOf('2026-12-04')).toBe('2026-11-30') // 금요일
  })
  it('월요일은 그대로, 일요일은 앞 월요일', () => {
    expect(weekStartOf('2026-11-30')).toBe('2026-11-30')
    expect(weekStartOf('2026-12-06')).toBe('2026-11-30')
  })
  it('달과 해를 넘겨도 맞음', () => {
    expect(weekStartOf('2027-01-01')).toBe('2026-12-28')
  })
})

describe('weekdayOf', () => {
  it('요일 코드', () => {
    expect(weekdayOf('2026-12-04')).toBe('FRI')
    expect(weekdayOf('2026-12-06')).toBe('SUN')
  })
})

describe('slots', () => {
  it('채운 만큼 앞에서부터', () => {
    expect(slots(1, 3)).toEqual([true, false, false])
  })
  it('목표를 넘긴 체크는 칸에 안 더함', () => {
    expect(slots(5, 3)).toEqual([true, true, true])
  })
  it('목표 0이면 칸 없음', () => {
    expect(slots(2, 0)).toEqual([])
  })
})

describe('memberSummary', () => {
  it('짝꿍은 닉네임님, 체크한 요일', () => {
    expect(memberSummary({ nickname: '현영', is_me: false, filled: 1, target: 3, checked_days: ['TUE'] })).toBe('현영님 3칸 중 1칸, 화요일')
  })
  it('나는 "나", 체크 없으면 요일 빼고', () => {
    expect(memberSummary({ nickname: '데모', is_me: true, filled: 0, target: 2, checked_days: [] })).toBe('나 2칸 중 0칸')
  })
})
