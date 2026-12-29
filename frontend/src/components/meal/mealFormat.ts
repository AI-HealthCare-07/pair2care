// frontend/src/components/meal/mealFormat.ts
// S-22·S-23에서 같이 쓰는 표시용 포맷 함수

import type { FoodRef, ServingUnit } from '../../api/meals'

/** 화면에 보여 줄 음식 이름. 분류 모델 이름이 있으면 그것, 검색용 음식(null)은 name (api.md 10장) */
export function foodName(food: Pick<FoodRef, 'name' | 'model_label'>): string {
  return food.model_label ?? food.name
}

/** 0.5 → '0.5인분', 1 → '1인분' */
export function portionLabel(p: number): string {
  return `${p}인분`
}

/** '1인분 515mL (499kcal)'. kcal이 null이면 '1인분 515mL'만 */
export function servingText(size: number, unit: ServingUnit, kcal: number | null): string {
  const u = unit === 'ML' ? 'mL' : 'g'
  const base = `1인분 ${Math.round(size).toLocaleString('ko-KR')}${u}`
  return kcal == null ? base : `${base} (${Math.round(kcal)}kcal)`
}
