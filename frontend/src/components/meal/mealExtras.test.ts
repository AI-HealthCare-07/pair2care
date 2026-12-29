import { describe, expect, it } from 'vitest'
import type { ExtraFood, Food } from '../../api/meals'
import { extraFoodNames, extraIdsToSave, extraOptions, toggleExtra } from './mealExtras'

const food = (id: number, name: string, model_label: string | null = null) => ({ id, name, model_label }) as Food
const FOODS = [food(41, '배추김치'), food(30, '쌀밥'), food(31, '잡곡밥'), food(50, '김치볶음밥'), food(42, '깍두기')]
const OPTIONS = extraOptions(FOODS)

describe('extraOptions (밥과 반찬 버튼)', () => {
  it('이름이 정확히 같은 음식만 정한 순서로, 없는 음식은 뺌', () => {
    expect(OPTIONS).toEqual({
      rice: [{ id: 30, name: '쌀밥' }, { id: 31, name: '잡곡밥' }],
      sides: [{ id: 41, name: '배추김치' }, { id: 42, name: '깍두기' }],
    })
  })

  it('하나도 없으면 null (칸을 숨김)', () => {
    expect(extraOptions([food(50, '김치볶음밥')])).toBeNull()
  })
})

describe('toggleExtra', () => {
  it('밥은 하나만: 다른 밥을 누르면 바뀌고, 고른 밥을 다시 누르면 빠짐', () => {
    expect(toggleExtra([30, 41], 31, OPTIONS!)).toEqual([41, 31])
    expect(toggleExtra([30, 41], 30, OPTIONS!)).toEqual([41])
  })

  it('반찬은 여러 개', () => {
    expect(toggleExtra([30, 41], 42, OPTIONS!)).toEqual([30, 41, 42])
    expect(toggleExtra([41, 42], 41, OPTIONS!)).toEqual([42])
  })
})

describe('extraIdsToSave (10-5 extra_food_ids)', () => {
  it('고른 그대로 보내고, 안 골랐으면 빈 목록', () => {
    expect(extraIdsToSave([30, 41], '콩나물국', OPTIONS)).toEqual([30, 41])
    expect(extraIdsToSave([], '콩나물국', OPTIONS)).toEqual([])
  })

  it('누른 순서와 상관없이 밥 먼저, 반찬은 버튼 순서로', () => {
    expect(extraIdsToSave([42, 41, 30], '콩나물국', OPTIONS)).toEqual([30, 41, 42])
  })

  it('고른 음식이 이미 밥이면 밥은 빼고 보냄', () => {
    expect(extraIdsToSave([30, 41], '비빔밥', OPTIONS)).toEqual([41])
  })

  it('버튼을 못 불러왔으면 보내지 않음 (저장된 밥과 반찬을 지우지 않게)', () => {
    expect(extraIdsToSave([30, 41], '콩나물국', null)).toBeUndefined()
    expect(extraIdsToSave([], '비빔밥', null, [])).toBeUndefined()
  })

  it('버튼을 못 불러왔어도 밥 음식으로 바꾸면 저장된 밥은 뺌', () => {
    const saved = [{ food_id: 30, name: '쌀밥', kcal: 332 }, { food_id: 41, name: '배추김치', kcal: 19 }]
    expect(extraIdsToSave([30, 41], '비빔밥', null, saved)).toEqual([41])
    expect(extraIdsToSave([30, 41], '콩나물국', null, saved)).toBeUndefined()
  })
})

describe('extraFoodNames (S-23, 목록)', () => {
  it('이름을 이어서, 없거나 옛 서버 응답이면 null', () => {
    const extras: ExtraFood[] = [{ food_id: 30, name: '쌀밥', kcal: 332 }, { food_id: 41, name: '배추김치', kcal: 19 }]
    expect(extraFoodNames(extras)).toBe('쌀밥, 배추김치')
    expect(extraFoodNames([])).toBeNull()
    expect(extraFoodNames(undefined)).toBeNull()
  })
})
