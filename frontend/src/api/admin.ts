// frontend/src/api/admin.ts
// api.md 14장 백오피스 (식단 사진 라벨링). 총괄, 운영 관리자만 (users.admin_role), 아니면 403.
// 화면은 이 파일을 직접 부르지 않고 adminApi.ts를 씀 (가짜 모드 전환).
import { request, type MealStatus, type ServingUnit } from './meals'

export type LabeledFilter = 'unlabeled' | 'labeled' | 'all'

/** 음식 이름은 화면에 보이는 이름 (foods.model_label, 검색용 음식이면 foods.name) */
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

/** 14-2. 18종 음식(food_id)은 서버가 이름으로 정함 */
export interface MealLabelBody {
  name: string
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

// ─────────────────────────────────────────────
// 14-3, 14-4 새 음식 후보 (18종 밖 라벨 이름마다 식약처 코드와 1인분 영양값)
// ─────────────────────────────────────────────

export interface FoodNutrition {
  mfds_code: string
  serving_size: number
  serving_unit: ServingUnit
  kcal: number | null
  carbs_g: number | null
  sugar_g: number | null
  sodium_mg: number | null
  protein_g: number | null
  fat_g: number | null
}

export interface FoodCandidateItem {
  name: string
  photo_count: number
  nutrition: (FoodNutrition & { updated_at: string }) | null
}

/** 14-0 어드민 메인 숫자 카드 (개수만이라 조회 관리자도 봄) */
export interface AdminSummary {
  unlabeled_meals: number
  /** 라벨 없는 것 중 사용자 선택이 모델 1위와 다른 것 */
  mismatch_meals: number
  labeled_meals: number
  food_candidates: number
  candidates_without_nutrition: number
  /** 아직 안 끝난 계정 삭제 요청 */
  deletion_requests: number
}

export async function getAdminSummary(): Promise<AdminSummary> {
  return request<AdminSummary>('/admin/summary')
}

/** 14-3 18종 밖 라벨 이름마다 사진 수와 영양 정보 (사진 많은 순) */
export async function listFoodCandidates(): Promise<FoodCandidateItem[]> {
  const data = await request<{ items: FoodCandidateItem[] }>('/admin/food-candidates')
  return data.items
}

/** 14-4 식약처 식품코드와 1인분 영양값 넣기, 고치기 (덮어씀) */
export async function putFoodCandidate(name: string, body: FoodNutrition): Promise<FoodCandidateItem['nutrition']> {
  return request<FoodCandidateItem['nutrition']>(`/admin/food-candidates/${encodeURIComponent(name)}`, {
    method: 'PUT',
    body: JSON.stringify(body),
  })
}

// ─────────────────────────────────────────────
// 14-5, 14-6 계정 삭제 요청 (총괄만)
// ─────────────────────────────────────────────

export interface DeletionRequest {
  id: number
  user_id: number
  /** 요청한 사람과 맞춰 볼 때 씀. 지운 뒤에는 null */
  masked_email: string | null
  /** INCOMPLETE : 계정은 지웠는데 사진 삭제나 완료 메일이 남음. 다시 처리하면 이어서 함. MAIL_CHECK : 메일이 갔는지 몰라 다시 보내지 않음 */
  status: 'REQUESTED' | 'INCOMPLETE' | 'MAIL_CHECK' | 'DONE'
  requested_at: string
  erased_at: string | null
}

export async function listDeletionRequests(): Promise<DeletionRequest[]> {
  const data = await request<{ items: DeletionRequest[] }>('/admin/deletion-requests')
  return data.items
}

/** 계정, 건강 기록, 사진을 지우고 완료 메일을 보냄. 되돌릴 수 없음 */
export async function processDeletionRequest(id: number): Promise<DeletionRequest> {
  return request<DeletionRequest>(`/admin/deletion-requests/${id}/process`, { method: 'POST' })
}
