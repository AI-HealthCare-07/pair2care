// frontend/src/components/meal/mealSlots.ts
// S-21(기록 > 식단 탭)에서 쓰는 끼니 구분·날짜·행 요약 유틸

import type { MealListItem } from '../../api/meals'
import { extraFoodNames } from './mealExtras'
import { foodName } from './mealFormat'

/** 하루 기준 열량 (api.md 10-9: 2,000kcal 기준, 모두 같은 값) */
export const DAILY_KCAL = 2000

export type Slot = '아침' | '점심' | '저녁'
export const SLOTS: Slot[] = ['아침', '점심', '저녁']

/**
 * 먹은 시각으로 끼니 이름을 붙임. API에는 끼니 구분이 없어서 화면에서만 쓰는 표시용 규칙.
 * eaten_at은 서버가 +09:00(KST)로 주므로 문자열의 시(hour)를 그대로 읽음.
 */
export function slotOf(eatenAt: string): Slot {
  const hour = Number(eatenAt.slice(11, 13))
  if (hour < 11) return '아침'
  if (hour < 16) return '점심'
  return '저녁'
}

export interface SlotGroup {
  slot: Slot
  items: MealListItem[]
  /** 음식을 고른 기록의 열량 합. 고른 기록이 없으면 undefined, 고른 기록에 모두 열량 정보가 없으면 null */
  kcal: number | null | undefined
}

/** 하루 기록을 끼니별로 묶음. 기록이 없는 끼니도 넣어 늘 셋, 같은 끼니 안은 받은 순서(먹은 시각 순) 그대로 */
export function groupBySlot(items: MealListItem[]): SlotGroup[] {
  return SLOTS.map((slot) => {
    const slotItems = items.filter((item) => slotOf(item.eaten_at) === slot)
    return { slot, items: slotItems, kcal: sumKcal(slotItems) }
  })
}

/** 일부만 열량 정보가 없으면 있는 값만 더함 (하루 합계 daily_total과 같은 방식, api.md 10-3) */
function sumKcal(items: MealListItem[]): number | null | undefined {
  const picked = items.filter((item) => item.food)
  if (picked.length === 0) return undefined
  const known = picked.map((item) => item.nutrients?.kcal ?? null).filter((kcal) => kcal !== null)
  return known.length > 0 ? known.reduce((sum, kcal) => sum + kcal, 0) : null
}

/** 끼니별 대표 시각. 지난 끼니는 실제 먹은 시각을 알 수 없어 이 값으로 저장함 */
const SLOT_TIME: Record<Slot, string> = { 아침: '08:00', 점심: '12:30', 저녁: '18:30' }

/** 기기 시간대와 상관없이 KST로 본 시각. 'YYYY-MM-DDTHH:mm:ss+09:00' */
function kstIso(now: Date): string {
  return `${new Date(now.getTime() + 9 * 60 * 60 * 1000).toISOString().slice(0, 19)}+09:00`
}

/** 아직 안 온 끼니를 눌렀을 때 안내에 쓰는 시작 시각 (slotOf 경계와 같음). 아침은 하루의 첫 끼니라 안 온 경우가 없음 */
const SLOT_OPENS: Record<Exclude<Slot, '아침'>, string> = { 점심: '점심은 오전 11시', 저녁: '저녁은 오후 4시' }

/** 올려도 되면 eatenAt(없으면 서버가 지금으로 저장), 안 되면 blocked(안내 문구) */
export type SlotUpload = { eatenAt?: string; blocked?: undefined } | { eatenAt?: undefined; blocked: string }

/**
 * "+ 기록" 칸으로 올릴 때 서버에 보낼 먹은 시각(eaten_at, api.md 10-1).
 * 지난 끼니는 대표 시각, 지금 끼니는 보내지 않음(대표 시각이 아직 미래면 서버가 422로 막음), 아직 안 온 끼니는 막음.
 */
export function slotUpload(date: string, slot: Slot, now: Date): SlotUpload {
  const nowKst = kstIso(now)
  const current = slotOf(nowKst)
  const isToday = date === nowKst.slice(0, 10) // 자정을 넘겨 켜 둔 화면이면 모든 끼니가 지난 끼니
  if (isToday && slot === current) return {}
  if (isToday && slot !== '아침' && SLOTS.indexOf(slot) > SLOTS.indexOf(current)) {
    return { blocked: `${SLOT_OPENS[slot]}부터 기록할 수 있어요. 지금 먹은 식단은 '식단 사진 올리기'로 올려 주세요.` }
  }
  return { eatenAt: `${date}T${SLOT_TIME[slot]}:00+09:00` }
}

/** 끼니가 시작하는 시각 (slotOf 경계와 같음) */
const SLOT_START: Record<Slot, string> = { 아침: '00:00', 점심: '11:00', 저녁: '16:00' }

/**
 * 저장한 기록의 끼니를 바꿀 때 보낼 먹은 시각 (api.md 10-5). 날짜는 그대로 두고, 같은 끼니면 보낼 것이 없음.
 * 오늘의 지금 끼니는 시작 시각을 보냄 : 지금 시각이나 대표 시각은 기기 시계가 빠르면 서버가 미래로 보고 400으로 막음
 */
export function slotChange(savedEatenAt: string, slot: Slot, now: Date): SlotUpload {
  if (slotOf(savedEatenAt) === slot) return {}
  const date = savedEatenAt.slice(0, 10)
  const upload = slotUpload(date, slot, now)
  if (upload.blocked !== undefined || upload.eatenAt) return upload
  return { eatenAt: `${date}T${SLOT_START[slot]}:00+09:00` }
}

/** 지금의 날짜와 끼니 (KST) */
export function currentSlot(now: Date): { date: string; slot: Slot } {
  const nowKst = kstIso(now)
  return { date: nowKst.slice(0, 10), slot: slotOf(nowKst) }
}

/** 오늘 날짜(KST) YYYY-MM-DD */
export function todayKst(): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul' }).format(new Date())
}

/**
 * S-23(영양 결과, /records/meals/:id/result)이 아직 없음 → false인 동안은 결과 화면 대신
 * 목록·고르기 화면으로 보냄 (404 방지). S-23 PR에서 true로 바꾸면 결과 화면으로 이동.
 */
export const RESULT_PAGE_READY = true

/** 음식을 저장한 직후 이동할 곳: S-23이 있으면 결과, 없으면 목록 */
export function afterSavePath(mealId: number): string {
  return RESULT_PAGE_READY ? `/records/meals/${mealId}/result` : '/records/meals'
}

/**
 * 행을 눌렀을 때 이동할 곳: 음식을 골랐고 S-23이 있으면 결과, 아니면 고르기(S-22, 고른 음식이 선택된 채 열림).
 * 분류 상태는 안 봄: 분류가 실패(FAILED)해도 직접 골라 저장할 수 있어서(10-5) 음식이 있으면 결과가 있음 (#183 지희 님 리뷰)
 */
export function mealRoute(item: MealListItem): string {
  return RESULT_PAGE_READY && item.food
    ? `/records/meals/${item.id}/result`
    : `/records/meals/${item.id}`
}

export interface RowSummary {
  title: string
  /** 같이 먹은 밥과 반찬 이름. 없으면 null */
  extras: string | null
  /** 음식을 고른 행만 true. kcal이 null이면 "정보 없음" 표시 */
  picked: boolean
  kcal: number | null
}

export function rowSummary(item: MealListItem): RowSummary {
  if (item.food) {
    return {
      title: `${foodName(item.food)} ${item.portion}인분`,
      extras: extraFoodNames(item.extra_foods),
      picked: true,
      kcal: item.nutrients?.kcal ?? null,
    }
  }
  if (item.status === 'PENDING' || item.status === 'PROCESSING') {
    return { title: '사진을 분석하고 있어요', extras: null, picked: false, kcal: null }
  }
  if (item.status === 'FAILED') {
    return { title: '분석하지 못했어요. 직접 골라 주세요', extras: null, picked: false, kcal: null }
  }
  return { title: '음식을 골라 주세요', extras: null, picked: false, kcal: null }
}
