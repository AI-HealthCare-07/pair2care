import { describe, expect, it } from 'vitest'
import type { Food, MealCandidate, MealDetail } from '../../api/meals'
import { fromCandidate, fromFood, isFoodNotFound, PICK_FIRST_HINT, PICK_FROM_LIST_HINT, saveState, searchMissingText, selectedChoice, showSaveArea, updateBody } from './mealPick'

describe('saveState', () => {
  it('고른 음식이 없으면 저장을 막고 먼저 누르라고 안내함', () => {
    expect(saveState({ searching: false, hasChoice: false })).toEqual({ disabled: true, hint: PICK_FIRST_HINT })
    expect(PICK_FIRST_HINT).toBe('맞는 음식을 먼저 눌러 주세요')
  })

  it('음식을 고르면 저장할 수 있고 안내가 사라짐', () => {
    expect(saveState({ searching: false, hasChoice: true })).toEqual({ disabled: false, hint: null })
  })

  it('검색창이 열려 있으면 고른 음식이 있어도 저장을 막고 목록에서 고르라고 안내함', () => {
    expect(saveState({ searching: true, hasChoice: true })).toEqual({ disabled: true, hint: PICK_FROM_LIST_HINT })
    expect(saveState({ searching: true, hasChoice: false })).toEqual({ disabled: true, hint: PICK_FROM_LIST_HINT })
    expect(PICK_FROM_LIST_HINT).toBe('목록에서 음식을 골라야 계산할 수 있어요')
  })
})

describe('showSaveArea (인분과 저장 버튼)', () => {
  it('고른 음식이 있거나 누를 후보가 있으면 보임', () => {
    expect(showSaveArea({ hasChoice: true, candidateCount: 0 })).toBe(true) // 실패한 사진에서 검색으로 고름
    expect(showSaveArea({ hasChoice: false, candidateCount: 5 })).toBe(true)
  })

  it('누를 후보도 고른 음식도 없으면 숨김', () => {
    expect(showSaveArea({ hasChoice: false, candidateCount: 0 })).toBe(false)
  })
})

describe('isFoodNotFound (음식 사진이 아닌 것 같을 때, api.md 10-4)', () => {
  it('서버가 의심한 사진이고 아직 음식을 안 골랐으면 안내함', () => {
    expect(isFoodNotFound({ is_food_suspect: true }, false)).toBe(true)
  })

  it('검색으로 음식을 골랐거나 저장했으면 안내를 지움 (잘못 의심한 사진)', () => {
    expect(isFoodNotFound({ is_food_suspect: true }, true)).toBe(false)
  })

  it('의심하지 않은 사진이면 후보가 비어도 안내하지 않음', () => {
    expect(isFoodNotFound({ is_food_suspect: false }, false)).toBe(false)
  })

  it('이 값이 없던 서버 응답이면 안내하지 않음 (화면이 먼저 배포된 경우)', () => {
    expect(isFoodNotFound({}, false)).toBe(false)
  })
})

describe('searchMissingText (음식 검색 API가 아직 없을 때)', () => {
  it('후보가 있으면 맞는 후보가 없을 때만 기다리라고 함 (비슷한 음식을 고르라고 권하지 않음)', () => {
    expect(searchMissingText(5)).toBe('직접 검색은 아직 준비 중이에요. 후보에 맞는 음식이 없으면 조금만 기다려 주세요.')
  })

  it('후보가 없으면 후보 얘기를 하지 않음', () => {
    expect(searchMissingText(0)).toBe('직접 검색은 아직 준비 중이에요. 조금만 기다려 주세요.')
  })
})

describe('selectedChoice', () => {
  const candidate = (food_id: number, model_label: string) =>
    ({ food_id, model_label, serving_size: 500, serving_unit: 'ML', kcal: 300 }) as MealCandidate
  const candidates = [candidate(1, '육개장'), candidate(2, '닭개장')]
  const food = (id: number, model_label: string) =>
    ({ id, model_label, serving_size: 500, serving_unit: 'ML' }) as MealDetail['food']

  const unsaved = { nutrients: null, portion: 1 as const }

  it('후보만 있으면 아무것도 선택하지 않음 (첫 후보가 틀려도 확인 없이 저장되지 않게)', () => {
    expect(selectedChoice(null, { food: null, candidates, ...unsaved })).toBeNull()
    expect(selectedChoice(null, { food: null, candidates: null, ...unsaved })).toBeNull()
  })

  it('이미 저장한 음식이 있으면 그 음식 (후보 밖에서 검색으로 고른 음식도)', () => {
    expect(selectedChoice(null, { food: food(2, '닭개장'), candidates, ...unsaved })).toEqual(fromCandidate(candidates[1]))
    expect(selectedChoice(null, { food: food(9, '짬뽕'), candidates, ...unsaved })).toMatchObject({ food_id: 9, label: '짬뽕', kcal: null })
  })

  it('후보 밖 음식을 다시 열면 저장된 kcal에서 1인분 kcal을 보여 줌 (12/21 현지 QA)', () => {
    const nutrients = { kcal: 1096 } as MealDetail['nutrients']
    expect(selectedChoice(null, { food: food(9, '짬뽕'), candidates, nutrients, portion: 2 })).toMatchObject({ kcal: 548 })
  })

  it('밥과 반찬이 있으면 그 kcal을 뺀, 고른 음식의 1인분 kcal을 보여 줌', () => {
    const nutrients = { kcal: 1447 } as MealDetail['nutrients']
    const extra_foods = [{ food_id: 30, name: '쌀밥', kcal: 332 }, { food_id: 41, name: '배추김치', kcal: 19 }]
    expect(selectedChoice(null, { food: food(9, '짬뽕'), candidates, nutrients, portion: 2, extra_foods })).toMatchObject({ kcal: 548 })
  })

  it('저장한 검색용 음식(model_label이 null)을 다시 열어도 이름이 나옴', () => {
    const pizza = { id: 19, name: '콤비네이션피자', model_label: null, serving_size: 200, serving_unit: 'G' } as MealDetail['food']
    expect(selectedChoice(null, { food: pizza, candidates, ...unsaved })).toMatchObject({ food_id: 19, label: '콤비네이션피자' })
  })

  it('직접 누른 음식이 저장한 음식보다 먼저', () => {
    const picked = fromCandidate(candidates[0])
    expect(selectedChoice(picked, { food: food(2, '닭개장'), candidates, ...unsaved })).toBe(picked)
  })
})

describe('fromFood (검색해서 고른 음식)', () => {
  const food = (name: string, model_label: string | null) =>
    ({ id: 19, name, model_label, serving_size: 200, serving_unit: 'G', kcal: 548 }) as Food

  it('검색용 음식은 name, 분류 음식은 model_label이 카드 이름', () => {
    expect(fromFood(food('콤비네이션피자', null))).toEqual({
      food_id: 19,
      label: '콤비네이션피자',
      serving_size: 200,
      serving_unit: 'G',
      kcal: 548,
    })
    expect(fromFood(food('게장_간장', '간장게장')).label).toBe('간장게장')
  })
})

describe('updateBody (저장할 때 10-5로 보낼 값)', () => {
  const eatenAt = '2026-12-16T19:00:00+09:00'
  const now = new Date('2026-12-16T19:05:00+09:00')
  const base = { foodId: 14, portion: 1.5 as const, extraFoodIds: undefined, eatenAt, now }

  it('끼니를 안 바꿨거나 같은 끼니를 눌렀으면 먹은 시각을 안 보냄', () => {
    expect(updateBody({ ...base, slot: null })).toEqual({ food_id: 14, portion: 1.5 })
    expect(updateBody({ ...base, slot: '저녁' })).toEqual({ food_id: 14, portion: 1.5 })
  })

  it('끼니를 바꿨으면 음식, 인분과 같이 보냄', () => {
    expect(updateBody({ ...base, slot: '점심' })).toEqual({ food_id: 14, portion: 1.5, eaten_at: '2026-12-16T12:30:00+09:00' })
  })

  it('밥과 반찬은 빈 목록이면 비우라고 보내고, undefined면 안 보냄', () => {
    expect(updateBody({ ...base, slot: null, extraFoodIds: [] })).toEqual({ food_id: 14, portion: 1.5, extra_food_ids: [] })
    expect(updateBody({ ...base, slot: null })).not.toHaveProperty('extra_food_ids')
  })
})
