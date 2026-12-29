import { describe, expect, it } from 'vitest'
import { memberSummary, sharedDays, slots, weekStartOf, weekdayOf, withToday } from './progress'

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

describe('sharedDays', () => {
  it('둘 다 체크한 요일만, 월요일부터', () => {
    expect(sharedDays([{ checked_days: ['WED', 'MON', 'FRI'] }, { checked_days: ['MON', 'TUE', 'WED'] }])).toEqual(['MON', 'WED'])
  })
  it('겹치는 날이 없으면 없음', () => {
    expect(sharedDays([{ checked_days: ['MON'] }, { checked_days: [] }])).toEqual([])
  })
  it('혼자면 체크한 날이 있어도 없음', () => {
    expect(sharedDays([{ checked_days: ['MON'] }])).toEqual([])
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

describe('withToday (#353 화면 기준 날짜로 다시 계산)', () => {
  const base = { isOver: false, canCheck: true, startsOn: '2026-12-01', endsOn: '2026-12-10' }
  it('불러온 뒤 종료일이 지나면 끝난 것으로, 체크도 막음', () => {
    expect(withToday(base, '2026-12-10')).toMatchObject({ isOver: false, canCheck: true })
    expect(withToday(base, '2026-12-11')).toMatchObject({ isOver: true, canCheck: false })
  })
  it('시작 전엔 체크를 막음', () => {
    expect(withToday(base, '2026-11-30').canCheck).toBe(false)
  })
  it('불러올 때 막힌 것은 날짜가 바뀌어도 그대로 막음', () => {
    expect(withToday({ ...base, canCheck: false }, '2026-12-05').canCheck).toBe(false)
    expect(withToday({ ...base, isOver: true, endsOn: null }, '2026-12-05').isOver).toBe(true)
  })
})
