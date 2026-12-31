// frontend/src/components/meal/mealPick.ts
// 음식 고르기(S-22) 저장 버튼 상태. 사용자가 직접 누른 음식만 저장함 (첫 후보를 미리 선택하지 않음, 12/16)

import type { Food, MealCandidate, MealDetail, Portion, ServingUnit, UpdateMealBody } from '../../api/meals'
import { foodName } from './mealFormat'
import { slotChange, type Slot } from './mealSlots'

export const PICK_FIRST_HINT = '맞는 음식을 먼저 눌러 주세요'
export const PICK_FROM_LIST_HINT = '목록에서 음식을 골라야 계산할 수 있어요'

export interface SaveState {
  disabled: boolean
  hint: string | null
}

/**
 * 고른 음식이 없으면 저장을 막음. 검색창이 열려 있으면 이전에 고른 음식으로 저장되지 않게
 * 검색 결과에서 고르기 전까지 막음 (닫으면 원래 선택으로 다시 저장 가능)
 */
export function saveState({ searching, hasChoice }: { searching: boolean; hasChoice: boolean }): SaveState {
  if (searching) return { disabled: true, hint: PICK_FROM_LIST_HINT }
  if (!hasChoice) return { disabled: true, hint: PICK_FIRST_HINT }
  return { disabled: false, hint: null }
}

/** 인분과 저장 버튼을 보일지. 누를 후보도 고른 음식도 없으면 "먼저 눌러 주세요"가 뜨지 않게 숨김 */
export function showSaveArea({ hasChoice, candidateCount }: { hasChoice: boolean; candidateCount: number }): boolean {
  return hasChoice || candidateCount > 0
}

/** 음식 검색 API(10-8)가 아직 없을 때 "직접 검색하기" 자리에 보여 줄 안내 */
export function searchMissingText(candidateCount: number): string {
  return candidateCount > 0
    ? '직접 검색은 아직 준비 중이에요. 후보에 맞는 음식이 없으면 조금만 기다려 주세요.'
    : '직접 검색은 아직 준비 중이에요. 조금만 기다려 주세요.'
}

/** 화면에서 고른 음식 (후보·직접 검색·이미 저장된 음식 모두 이 모양으로 맞춤) */
export interface Choice {
  food_id: number
  label: string
  serving_size: number
  serving_unit: ServingUnit
  kcal: number | null
}

export const fromCandidate = (c: MealCandidate): Choice => ({
  food_id: c.food_id,
  label: c.model_label,
  serving_size: c.serving_size,
  serving_unit: c.serving_unit,
  kcal: c.kcal,
})

export const fromFood = (f: Food): Choice => ({
  food_id: f.id,
  label: foodName(f),
  serving_size: f.serving_size,
  serving_unit: f.serving_unit,
  kcal: f.kcal,
})

/** 음식 사진이 아닌 것 같아 후보가 없는 식단인지. 잘못 본 것일 수 있어 음식을 고르면 안내를 지움 (api.md 10-4) */
export function isFoodNotFound(meal: Partial<Pick<MealDetail, 'is_food_suspect'>>, hasChoice: boolean): boolean {
  return meal.is_food_suspect === true && !hasChoice
}

/**
 * 화면에 선택돼 보이고 저장될 음식: 직접 누른 음식 > 이미 저장한 음식, 둘 다 없으면 null.
 * 후보를 미리 선택하지 않음 (1순위가 틀려도 확인 없이 저장되지 않게, api.md 10-4)
 */
export function selectedChoice(
  userChoice: Choice | null,
  meal: Pick<MealDetail, 'food' | 'candidates' | 'nutrients' | 'portion' | 'extra_foods'>,
): Choice | null {
  if (userChoice) return userChoice
  const { food } = meal
  if (!food) return null
  const hit = meal.candidates?.find((c) => c.food_id === food.id)
  if (hit) return fromCandidate(hit)
  // 후보 밖에서 고른 음식은 응답에 1인분 kcal이 없어, 저장된 kcal(1인분 × 인분 + 밥과 반찬)에서 거꾸로 구함
  const extraKcal = (meal.extra_foods ?? []).reduce((sum, extra) => sum + (extra.kcal ?? 0), 0)
  const kcal = meal.nutrients?.kcal == null ? null : (meal.nutrients.kcal - extraKcal) / meal.portion
  return { food_id: food.id, label: foodName(food), serving_size: food.serving_size, serving_unit: food.serving_unit, kcal }
}

interface UpdateInput {
  foodId: number
  portion: Portion
  /** undefined면 저장된 밥과 반찬을 그대로 둠 */
  extraFoodIds: number[] | undefined
  /** 직접 누른 끼니. 안 눌렀으면 null */
  slot: Slot | null
  /** 저장된 먹은 시각 */
  eatenAt: string
  now: Date
}

/** 저장할 때 보낼 값 (api.md 10-5). 끼니가 실제로 바뀔 때만 먹은 시각을 넣음 */
export function updateBody({ foodId, portion, extraFoodIds, slot, eatenAt, now }: UpdateInput): UpdateMealBody {
  const changedEatenAt = slot ? slotChange(eatenAt, slot, now).eatenAt : undefined
  return {
    food_id: foodId,
    portion,
    ...(extraFoodIds && { extra_food_ids: extraFoodIds }),
    ...(changedEatenAt && { eaten_at: changedEatenAt }),
  }
}
