// frontend/src/components/meal/mealDays.ts
// S-21 식단 목록의 날짜 이동 (REQ-FOOD-001, api.md 10-3). 날짜는 KST 'YYYY-MM-DD' 글자로만 다룸

import { mealsApi } from '../../api/mealsApi'
import { todayKst } from './mealSlots'

const LIST_PATH = '/records/meals'
const WEEKDAYS = ['일', '월', '화', '수', '목', '금', '토']

// 시간대에 따라 하루가 밀리지 않게 UTC 자정으로만 계산함
const toUtc = (day: string) => new Date(`${day}T00:00:00Z`)
const toDay = (date: Date) => date.toISOString().slice(0, 10)

/** 식단 화면의 오늘. 가짜 모드(VITE_USE_MOCK=true)면 가짜 데이터가 들어 있는 날짜, 아니면 오늘(KST) */
export const mealToday = () => mealsApi.demoDate ?? todayKst()

/** 주소의 ?date= 값. 없거나, 없는 날짜거나, 미래면 오늘 */
export function dayFromQuery(value: string | null, today: string): string {
  if (!value || !/^[1-9]\d{3}-\d{2}-\d{2}$/.test(value) || value > today) return today
  const date = toUtc(value)
  // 2026-02-30은 3월 2일로 넘어가므로 다시 글자로 바꿔 비교함
  return !Number.isNaN(date.getTime()) && toDay(date) === value ? value : today
}

export function shiftDay(day: string, amount: number): string {
  const date = toUtc(day)
  date.setUTCDate(date.getUTCDate() + amount)
  return toDay(date)
}

/** "12월 22일 (화)" */
export function dayLabel(day: string): string {
  const date = toUtc(day)
  return `${date.getUTCMonth() + 1}월 ${date.getUTCDate()}일 (${WEEKDAYS[date.getUTCDay()]})`
}

/** 그 날짜의 식단 목록 주소. 먹은 시각(eaten_at, +09:00)을 그대로 넘겨도 됨. 날짜를 모르면 오늘 */
export function mealListPath(dayOrTime: string | undefined, today: string): string {
  const day = dayFromQuery(dayOrTime?.slice(0, 10) ?? null, today)
  return day === today ? LIST_PATH : `${LIST_PATH}?date=${day}`
}

/** 상세로 갈 때 state로 넘긴 날짜 ({ day }). 식단을 못 불러와도 보던 목록으로 돌아가려고 씀. 없으면 undefined */
export function dayFromState(state: unknown): string | undefined {
  const day = (state as { day?: unknown } | null)?.day
  return typeof day === 'string' ? day : undefined
}
