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

  it('밥과 반찬은 1인분씩 더하고, 값이 없는 영양소는 합계도 없음 (10-5)', async () => {
    resetMock()
    const id = async (name: string) => (await listFoods(name))[0].id
    const [rice, kimchi] = [await id('쌀밥'), await id('배추김치')]
    const saved = await updateMeal(101, { food_id: 18, portion: 1.5, extra_food_ids: [rice, kimchi] })
    expect(saved.nutrients).toMatchObject({ kcal: 369.8, sodium_mg: 620.5 })
    expect(saved.extra_foods?.map((extra) => extra.name)).toEqual(['쌀밥', '배추김치'])
    expect((await listMeals(MOCK_DATE)).items.find((item) => item.id === 101)?.extra_foods).toEqual(saved.extra_foods)
    // 생략하면 그대로, []면 비움
    expect((await updateMeal(101, { portion: 1 })).nutrients?.sodium_mg).toBe(505.5)
    expect((await updateMeal(101, { extra_food_ids: [] })).nutrients?.sodium_mg).toBe(230)
    const dak = await updateMeal(104, { extra_food_ids: [rice] })
    expect(dak.nutrients).toMatchObject({ kcal: 504.2, carbs_g: null, fat_g: null })
  })

  it('밥과 반찬을 잘못 보내면 서버와 같은 오류 (10-5)', async () => {
    resetMock()
    await expect(updateMeal(101, { extra_food_ids: [21] })).rejects.toMatchObject({ status: 400 }) // 음식을 안 고름
    await expect(updateMeal(100, { extra_food_ids: [21, 999] })).rejects.toMatchObject({ status: 404 })
    await expect(updateMeal(100, { extra_food_ids: [21, 21] })).rejects.toMatchObject({ status: 422 })
    await expect(updateMeal(100, { extra_food_ids: [1, 2, 3, 4, 5, 6, 7] })).rejects.toMatchObject({ status: 422 })
  })
})
