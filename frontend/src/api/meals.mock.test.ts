import { describe, expect, it } from 'vitest'
import { PORTIONS } from './meals'
import { getMeal, listFoods, listMeals, resetMock, updateMeal } from './meals.mock'
import { MOCK_DATE } from './meals.mockDate'

describe('가짜 식단 API (서버 규칙과 같게)', () => {
  it('검색용 음식도 이름으로 찾음 (10-8)', async () => {
    expect((await listFoods('피자')).map((f) => [f.name, f.model_label])).toEqual([['콤비네이션피자', null]])
  })

  it('먹은 양은 0.5, 1, 1.5, 2, 3인분이고 영양값에 곱해짐 (10-5)', async () => {
    expect(PORTIONS).toEqual([0.5, 1, 1.5, 2, 3])
    const meal = (await listMeals(MOCK_DATE)).items.find((item) => item.food)!
    const [pizza] = await listFoods('콤비네이션피자')
    for (const portion of PORTIONS) {
      const saved = await updateMeal(meal.id, { food_id: pizza.id, portion })
      expect([saved.portion, saved.nutrients?.sodium_mg]).toEqual([portion, 882 * portion])
    }
    expect((await getMeal(meal.id)).portion).toBe(3)
  })

  it('지난날 식단은 그 날짜로만 나오고 하루 합계와 누적도 날짜마다 따로 셈 (10-3, 10-9)', async () => {
    resetMock()
    const today = await listMeals(MOCK_DATE)
    const before = await listMeals('2026-11-18')
    expect(today.items.map((m) => m.id)).toEqual([100, 101, 104, 102, 103])
    expect(before.items.map((m) => m.id)).toEqual([90, 91])
    expect(before.daily_total.kcal).toBe(640) // 삼계탕 0.5인분 396 + 김치찌개 1인분 244
    expect((await listMeals('2026-11-17')).items).toEqual([])
    // 전날 식단이 오늘 첫 끼니의 누적에 더해지지 않음
    const first = (await getMeal(100)).feedback!.items[0]
    expect(first.running_total).toBe(first.meal_value)
  })
})
