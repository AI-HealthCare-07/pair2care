// frontend/src/components/admin/adminFood.ts
// 새 음식 후보 영양 정보 입력 규칙 (api.md 14-4). 입력칸은 글자라 숫자로 바꾸고, 빈 칸은 null(식약처에 값 없음)
import type { FoodCandidateItem, FoodNutrition } from '../../api/admin'
import type { ServingUnit } from '../../api/meals'

export const NUTRIENT_FIELDS = [
  { key: 'kcal', text: '열량', unit: 'kcal' },
  { key: 'carbs_g', text: '탄수화물', unit: 'g' },
  { key: 'sugar_g', text: '당류', unit: 'g' },
  { key: 'sodium_mg', text: '나트륨', unit: 'mg' },
  { key: 'protein_g', text: '단백질', unit: 'g' },
  { key: 'fat_g', text: '지방', unit: 'g' },
] as const

export type NutrientKey = (typeof NUTRIENT_FIELDS)[number]['key']

/** 입력칸 상태 (모두 글자) */
export interface FoodForm {
  mfds_code: string
  serving_size: string
  serving_unit: ServingUnit
  nutrients: Record<NutrientKey, string>
}

const text = (value: number | null) => (value === null ? '' : String(value))

export function formFrom(item: FoodCandidateItem): FoodForm {
  const n = item.nutrition
  return {
    mfds_code: n?.mfds_code ?? '',
    serving_size: n ? String(n.serving_size) : '',
    serving_unit: n?.serving_unit ?? 'G',
    nutrients: Object.fromEntries(NUTRIENT_FIELDS.map((f) => [f.key, text(n ? n[f.key] : null)])) as Record<NutrientKey, string>,
  }
}

/** 소수 둘째 자리까지의 0 이상 숫자 (foods와 같은 칸). 아니면 NaN */
function amount(value: string): number {
  const trimmed = value.trim()
  return /^\d+(\.\d{1,2})?$/.test(trimmed) ? Number(trimmed) : Number.NaN
}

/** 입력 → 보낼 본문, 또는 고칠 곳 안내 */
export function toBody(form: FoodForm): { body: FoodNutrition } | { problem: string } {
  if (!form.mfds_code.trim()) return { problem: '식약처 식품코드를 써 주세요.' }
  const size = amount(form.serving_size)
  if (!(size > 0)) return { problem: '1인분 양은 0보다 큰 숫자로 써 주세요 (소수 둘째 자리까지).' }
  const nutrients: Partial<Record<NutrientKey, number | null>> = {}
  for (const f of NUTRIENT_FIELDS) {
    const raw = form.nutrients[f.key]
    if (!raw.trim()) {
      nutrients[f.key] = null
      continue
    }
    const value = amount(raw)
    if (Number.isNaN(value)) return { problem: `${f.text} 값은 0 이상 숫자로 써 주세요 (소수 둘째 자리까지).` }
    nutrients[f.key] = value
  }
  return {
    body: {
      mfds_code: form.mfds_code.trim(),
      serving_size: size,
      serving_unit: form.serving_unit,
      ...(nutrients as Record<NutrientKey, number | null>),
    },
  }
}
