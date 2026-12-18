import { describe, expect, it } from 'vitest'
import { PORTIONS } from './meals'
import { getMeal, listFoods, listMeals, updateMeal } from './meals.mock'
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
})
