// frontend/src/components/meal/mealSlots.test.ts
import { describe, expect, it } from 'vitest'
import type { MealListItem } from '../../api/meals'
import { mealRoute, rowSummary, slotOf, slotUpload, type Slot } from './mealSlots'

const row = (over: Partial<MealListItem>): MealListItem =>
  ({ id: 7, image_url: '', eaten_at: '2026-11-30T12:30:00+09:00', status: 'COMPLETED', food: null, portion: 1, nutrients: null, ...over }) as MealListItem
const FOOD = { id: 14, name: '육개장', model_label: '육개장' } as MealListItem['food']

describe('mealRoute (목록 행 → S-22·S-23)', () => {
  it('음식을 골랐으면 분류 상태와 상관없이 S-23', () => {
    expect(mealRoute(row({ food: FOOD }))).toBe('/records/meals/7/result')
    expect(mealRoute(row({ status: 'FAILED', food: FOOD }))).toBe('/records/meals/7/result') // 실패 뒤 직접 고름 (10-5)
  })
  it('음식을 안 골랐으면 S-22', () => {
    expect(mealRoute(row({}))).toBe('/records/meals/7')
    expect(mealRoute(row({ status: 'FAILED' }))).toBe('/records/meals/7')
    expect(mealRoute(row({ status: 'PROCESSING' }))).toBe('/records/meals/7')
  })
})

const kst = (date: string, hhmm: string) => new Date(`${date}T${hhmm}:00+09:00`)
const TODAY = '2026-12-16'

describe('slotUpload ("+ 기록" 칸으로 올릴 때 보낼 먹은 시각)', () => {
  it('지난 끼니는 그 날짜의 대표 시각이고, 목록에서 누른 끼니로 읽힘', () => {
    const cases: [Slot, string, string][] = [
      ['아침', '19:00', '2026-12-16T08:00:00+09:00'],
      ['점심', '19:00', '2026-12-16T12:30:00+09:00'],
      ['아침', '11:00', '2026-12-16T08:00:00+09:00'],
      ['점심', '16:00', '2026-12-16T12:30:00+09:00'],
    ]
    for (const [slot, now, eatenAt] of cases) {
      expect(slotUpload(TODAY, slot, kst(TODAY, now))).toEqual({ eatenAt })
      expect(slotOf(eatenAt)).toBe(slot)
    }
  })

  it('지금 끼니는 시각을 안 보냄 (대표 시각이 아직 미래면 서버가 422로 막음)', () => {
    const cases: [Slot, string][] = [
      ['아침', '07:00'],
      ['아침', '10:59'],
      ['점심', '11:00'],
      ['점심', '12:00'],
      ['점심', '15:59'],
      ['저녁', '16:00'],
      ['저녁', '17:00'],
    ]
    for (const [slot, now] of cases) expect(slotUpload(TODAY, slot, kst(TODAY, now))).toEqual({})
  })

  it('아직 안 온 끼니는 올리지 않고 언제부터 되는지 알려 줌', () => {
    const lunch = "점심은 오전 11시부터 기록할 수 있어요. 지금 먹은 식단은 '식단 사진 올리기'로 올려 주세요."
    const dinner = "저녁은 오후 4시부터 기록할 수 있어요. 지금 먹은 식단은 '식단 사진 올리기'로 올려 주세요."
    expect(slotUpload(TODAY, '점심', kst(TODAY, '10:59'))).toEqual({ blocked: lunch })
    expect(slotUpload(TODAY, '저녁', kst(TODAY, '09:00'))).toEqual({ blocked: dinner })
    expect(slotUpload(TODAY, '저녁', kst(TODAY, '15:59'))).toEqual({ blocked: dinner })
  })

  it('화면 날짜가 지난 날이면 지금이 몇 시든 그 날짜의 대표 시각 (자정을 넘겨 켜 둔 화면)', () => {
    const tomorrow = '2026-12-17'
    for (const now of ['00:00', '00:30', '08:30', '12:00', '19:00']) {
      expect(slotUpload(TODAY, '아침', kst(tomorrow, now))).toEqual({ eatenAt: '2026-12-16T08:00:00+09:00' })
      expect(slotUpload(TODAY, '점심', kst(tomorrow, now))).toEqual({ eatenAt: '2026-12-16T12:30:00+09:00' })
      expect(slotUpload(TODAY, '저녁', kst(tomorrow, now))).toEqual({ eatenAt: '2026-12-16T18:30:00+09:00' })
    }
  })

  it('자정 직후는 그날 아침으로 봄', () => {
    expect(slotUpload(TODAY, '아침', kst(TODAY, '00:30'))).toEqual({})
    expect(slotUpload(TODAY, '저녁', kst(TODAY, '00:30'))).toHaveProperty('blocked')
  })
})

describe('rowSummary (목록 행)', () => {
  it('같이 먹은 밥과 반찬 이름을 따로 주고, 없으면 null', () => {
    const extra_foods = [{ food_id: 30, name: '쌀밥', kcal: 332 }, { food_id: 41, name: '배추김치', kcal: 19 }]
    expect(rowSummary(row({ food: FOOD, extra_foods }))).toMatchObject({ title: '육개장 1인분', extras: '쌀밥, 배추김치' })
    expect(rowSummary(row({ food: FOOD })).extras).toBeNull()
  })
})
