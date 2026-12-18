// frontend/src/components/meal/mealFeedback.test.ts
import { describe, expect, it } from 'vitest'
import type { FeedbackItem, MealFeedback } from '../../api/meals'
import { formatAmount, formatPercent, highlights, nutrientTone, portionLabel, sortedItems } from './mealFeedback'

const item = (over: Partial<FeedbackItem> & Pick<FeedbackItem, 'key'>): FeedbackItem => ({
  meal_value: 10,
  meal_percent: 10,
  running_total: 10,
  daily_reference: 100,
  percent: 10,
  level: 'OK',
  ...over,
})

const fb = (items: FeedbackItem[], focus: MealFeedback['focus'] = [], watch: MealFeedback['watch'] = []): MealFeedback => ({
  basis: '2,000kcal 기준, 기록한 끼니 기준',
  focus,
  watch,
  notice: null,
  items,
})

describe('S-23 문구·순서 (api.md 10-9)', () => {
  it('퍼센트·양·인분 표시', () => {
    expect(formatPercent(47)).toBe('47%')
    expect(formatPercent(33.3)).toBe('33%')
    expect(formatPercent(273.7)).toBe('274%')
    expect(formatAmount(1266.3)).toBe('1,266.3')
    expect(portionLabel(1)).toBe('1인분')
    expect(portionLabel(0.5)).toBe('0.5인분')
  })

  it('퍼센트 경계값: 0은 0%, 1 미만은 "1% 미만", 100을 넘으면 100%로 내려 보이지 않음', () => {
    expect(formatPercent(0)).toBe('0%')
    expect(formatPercent(0.4)).toBe('1% 미만')
    expect(formatPercent(99.6)).toBe('100%')
    expect(formatPercent(100)).toBe('100%')
    expect(formatPercent(100.3)).toBe('101%')
  })

  it('영양소 순서는 나트륨 → 탄수화물 → 당류', () => {
    const f = fb([item({ key: 'sugar_g' }), item({ key: 'sodium_mg' }), item({ key: 'carbs_g' })])
    expect(sortedItems(f).map((i) => i.key)).toEqual(['sodium_mg', 'carbs_g', 'sugar_g'])
  })

  it('OK·null 항목은 강조 카드 없음', () => {
    const f = fb([
      item({ key: 'sodium_mg' }),
      item({ key: 'carbs_g', meal_value: null, meal_percent: null, running_total: null, percent: null, level: null }),
    ])
    expect(highlights(f)).toEqual([])
  })

  it('MEAL_HIGH: 담담한 문구, focus면 진단 이유를 앞에', () => {
    const f = fb([item({ key: 'sodium_mg', meal_value: 947, meal_percent: 47.4, percent: 47.4, level: 'MEAL_HIGH' })], ['sodium_mg'])
    const [h] = highlights(f)
    expect(h.title).toBe('나트륨이 하루 기준치의 47%예요')
    expect(h.detail).toBe('설문에 고혈압이 있다고 답해서 나트륨을 먼저 봤어요. 이 한 끼가 하루 기준치의 47%예요.')
  })

  it('DAILY_OVER: 누적 %와 이 끼니 %를 같이', () => {
    const f = fb([item({ key: 'sodium_mg', meal_percent: 63.3, percent: 105.5, level: 'DAILY_OVER' })])
    const [h] = highlights(f)
    expect(h.title).toBe('오늘 나트륨이 하루 기준치를 넘었어요')
    expect(h.detail).toBe('기록한 끼니까지 합치면 하루 기준치의 106%예요. 이 한 끼는 63%예요.')
  })

  it('순서: focus 먼저, 그다음 DAILY_OVER, 당류는 "당류가"', () => {
    const f = fb(
      [
        item({ key: 'sodium_mg', meal_percent: 40, percent: 120, level: 'DAILY_OVER' }),
        item({ key: 'sugar_g', meal_percent: 35, percent: 35, level: 'MEAL_HIGH' }),
        item({ key: 'carbs_g', meal_percent: 34, percent: 34, level: 'MEAL_HIGH' }),
      ],
      ['sugar_g', 'carbs_g'],
    )
    const hs = highlights(f)
    expect(hs.map((h) => h.key)).toEqual(['carbs_g', 'sugar_g', 'sodium_mg'])
    expect(hs[1].title).toBe('당류가 하루 기준치의 35%예요')
  })
})

describe('nutrientTone (10-9 focus 강조, watch 약한 표시)', () => {
  it('focus면 FOCUS, watch면 WATCH, 둘 다 아니면 null', () => {
    const feedback = fb([], ['sodium_mg'], ['sugar_g', 'carbs_g'])
    expect(nutrientTone(feedback, 'sodium_mg')).toBe('FOCUS')
    expect(nutrientTone(feedback, 'sugar_g')).toBe('WATCH')
    expect(nutrientTone(fb([]), 'carbs_g')).toBeNull()
  })
  it('둘 다 들어 있으면 focus가 이김 (서버는 안 보내지만 화면이 흔들리지 않게)', () => {
    expect(nutrientTone(fb([], ['sodium_mg'], ['sodium_mg']), 'sodium_mg')).toBe('FOCUS')
  })
})
