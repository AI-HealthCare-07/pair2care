// frontend/src/api/admin.ts
// api.md 14장 백오피스 (식단 사진 라벨링). 총괄, 운영 관리자만 (users.admin_role), 아니면 403.
// 화면은 이 파일을 직접 부르지 않고 adminApi.ts를 씀 (가짜 모드 전환).
import { request, type MealStatus } from './meals'

export type LabeledFilter = 'unlabeled' | 'labeled' | 'all'

/** 음식 이름은 foods.model_label (화면에 보이는 이름) */
export interface AdminFoodRef {
  id: number
  name: string
}

export interface AdminMealLabel {
  name: string
  food: AdminFoodRef | null
  labeled_at: string
}

export interface AdminMealItem {
  meal_id: number
  image_url: string
  eaten_at: string
  status: MealStatus
  model_version: string | null
  /** 모델 후보 앞 3개 (FAILED면 빈 배열) */
  candidates: { food_id: number; name: string; score: number }[]
  chosen_food: AdminFoodRef | null
  /** 사용자가 고른 음식이 모델 1위와 다름 */
  mismatch: boolean
  label: AdminMealLabel | null
}

export interface AdminMealList {
  items: AdminMealItem[]
  next_before_id: number | null
}

export interface MealLabelBody {
  name: string
  food_id: number | null
}

/** 14-1 라벨링할 사진 목록 (최신부터 30개) */
export async function listAdminMeals(labeled: LabeledFilter, beforeId?: number | null): Promise<AdminMealList> {
  const params = new URLSearchParams({ labeled })
  if (beforeId) params.set('before_id', String(beforeId))
  return request<AdminMealList>(`/admin/meals?${params}`)
}

/** 14-2 정답 라벨 달기, 고치기 */
export async function putMealLabel(mealId: number, body: MealLabelBody): Promise<AdminMealLabel> {
  return request<AdminMealLabel>(`/admin/meals/${mealId}/label`, { method: 'PUT', body: JSON.stringify(body) })
}
