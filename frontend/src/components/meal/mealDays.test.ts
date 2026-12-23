import { expect, it } from 'vitest'
import { dayFromQuery, dayFromState, dayLabel, mealListPath, shiftDay } from './mealDays'

const TODAY = '2026-12-23'

it('주소의 date를 그대로 씀', () => {
  expect(dayFromQuery('2026-12-22', TODAY)).toBe('2026-12-22')
  expect(dayFromQuery(TODAY, TODAY)).toBe(TODAY)
})

it('없거나, 날짜가 아니거나, 미래면 오늘', () => {
  for (const value of [null, '', 'abc', '2026-12-2', '2026-02-30', '2026-13-01', '0000-01-01', '2026-12-24', '2026-12-22T00:00'])
    expect(dayFromQuery(value, TODAY)).toBe(TODAY)
})

it('하루 앞뒤로 옮기면 월과 연도도 넘어감', () => {
  expect(shiftDay('2026-12-01', -1)).toBe('2026-11-30')
  expect(shiftDay('2026-12-31', 1)).toBe('2027-01-01')
  expect(shiftDay('2028-03-01', -1)).toBe('2028-02-29')
})

it('요일을 붙인 날짜 글자', () => {
  expect(dayLabel('2026-12-22')).toBe('12월 22일 (화)')
  expect(dayLabel('2026-11-01')).toBe('11월 1일 (일)')
})

it('목록 주소 : 오늘이면 date 없이, 지난날이면 date를 붙임', () => {
  expect(mealListPath(TODAY, TODAY)).toBe('/records/meals')
  expect(mealListPath('2026-12-22', TODAY)).toBe('/records/meals?date=2026-12-22')
})

it('먹은 시각(+09:00)을 넘기면 그 앞 날짜로', () => {
  expect(mealListPath('2026-12-22T00:10:00+09:00', TODAY)).toBe('/records/meals?date=2026-12-22')
  expect(mealListPath(undefined, TODAY)).toBe('/records/meals') // 식단을 못 불러와 날짜를 모름
})

it('상세로 넘긴 날짜 : 식단을 못 불러와도 보던 목록으로 돌아감', () => {
  expect(mealListPath(dayFromState({ day: '2026-12-22' }), TODAY)).toBe('/records/meals?date=2026-12-22')
  expect(dayFromState(null)).toBeUndefined() // 주소로 바로 들어옴
  expect(dayFromState({ day: 3 })).toBeUndefined()
})
