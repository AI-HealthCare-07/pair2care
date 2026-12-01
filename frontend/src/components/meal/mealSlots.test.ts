// frontend/src/components/meal/mealSlots.test.ts
import { describe, expect, it } from 'vitest'
import type { MealListItem } from '../../api/meals'
import { mealRoute } from './mealSlots'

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
