// frontend/src/api/admin.ts
// api.md 14장 백오피스 (식단 사진 라벨링). 총괄, 운영 관리자만 (users.admin_role), 아니면 403.
// 화면은 이 파일을 직접 부르지 않고 adminApi.ts를 씀 (가짜 모드 전환).
import { ApiError, apiFetch, toApiError } from './client'
import { request, type MealStatus, type ServingUnit } from './meals'
import type { UsageEvent } from './usage'
import type { AdminRole } from './users'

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
  /** 모델 후보 앞 3개 (FAILED거나 is_food_suspect면 빈 배열) */
  candidates: { food_id: number; name: string; score: number }[]
  /** 모델이 음식 사진이 아닌 것 같다고 봄 */
  is_food_suspect: boolean
  chosen_food: AdminFoodRef | null
  /** 사용자가 고른 음식이 모델 답과 다름 (음식이 아닌 것 같다고 봤는데 음식을 고른 것도) */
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

/** 14-0 대시보드 숫자 (개수만이라 조회 관리자도 봄) */
export interface AdminSummary {
  unlabeled_meals: number
  /** 라벨 없는 것 중 사용자 선택이 모델 1위와 다른 것 */
  mismatch_meals: number
  labeled_meals: number
  food_candidates: number
  candidates_without_nutrition: number
  /** 아직 안 끝난 계정 삭제 요청 */
  deletion_requests: number
  /** 활성 일반 회원 (팀 테스트 계정과 관리자는 뺌) */
  member_count: number
  joined_today_count: number
  /** 아래 둘은 총괄에게만 옴. deletion_requests의 일부라 더하지 않음 */
  mail_check_count?: number
  manager_counts?: ManagerCounts
  usage: UsageSummary
}

export type UsageStep = UsageEvent | 'CHALLENGE_CREATED' | 'CHAT_ASKED' | 'SURVEY_COMPLETED'

/** 최근 7일 이용 현황. 이용 기록에 동의한 회원만 (2-10) */
export interface UsageSummary {
  /** 세기 시작한 날 (YYYY-MM-DD) */
  since: string
  agreed_count: number
  steps: Record<UsageStep, { member_count: number; use_count: number }>
}

export async function getAdminSummary(): Promise<AdminSummary> {
  return request<AdminSummary>('/admin/summary')
}

export type UsagePeriod = 7 | 30 | 90

/** 14-15 고른 기간 전체와 날짜별 숫자 */
export interface UsageDetail extends UsageSummary {
  /** 오래된 날부터 오늘까지. 기록이 없는 날도 0으로 있음 */
  daily: { date: string; steps: UsageSummary['steps'] }[]
}

export async function getAdminUsage(days: UsagePeriod): Promise<UsageDetail> {
  return request<UsageDetail>(`/admin/usage?days=${days}`)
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
  /** 요청한 사람과 맞춰 볼 때 씀. 지운 뒤에는 MAIL_CHECK만 완료 메일을 받을 주소로 옴 */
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

/** 14-14 MAIL_CHECK를 보낸편지함에서 확인한 결과. 안 갔으면(false) 서버가 다시 보냄 */
export async function resolveMailCheck(id: number, wasSent: boolean): Promise<DeletionRequest> {
  return request<DeletionRequest>(`/admin/deletion-requests/${id}/mail-check`, {
    method: 'POST',
    body: JSON.stringify({ was_sent: wasSent }),
  })
}

// ─────────────────────────────────────────────
// 14-7 ~ 14-10 회원 현황, 관리자 현황 (총괄만)
// ─────────────────────────────────────────────

export type MemberKind = 'MEMBER' | 'TEST'

export interface Member {
  id: number
  nickname: string
  email: string
  kind: MemberKind
  created_at: string
  last_login: string | null
  /** DELETION_REQUESTED : 삭제를 접수했고 아직 지우기 전 */
  status: 'ACTIVE' | 'DELETION_REQUESTED'
}

export interface MemberDetail extends Member {
  notifications_enabled: boolean
  has_push_subscription: boolean
  deletion_request_id: number | null
  role_version: number
}

/** 날짜는 한국 날짜 YYYY-MM-DD, 양 끝 포함. member_id와 nickname은 둘 중 하나만 */
export interface MemberQuery {
  kind: MemberKind
  joined_from?: string
  joined_to?: string
  member_id?: number
  nickname?: string
}

export interface MemberList {
  items: Member[]
  next_cursor: number | null
}

/** 14-7 목록, 검색어가 있으면 14-8 검색 (검색어가 주소와 접근 로그에 남지 않게 본문으로 보냄) */
export async function listMembers(query: MemberQuery, cursor?: number | null): Promise<MemberList> {
  const body = cursor ? { ...query, cursor } : query
  if (query.member_id !== undefined || query.nickname !== undefined)
    return request<MemberList>('/admin/members/search', { method: 'POST', body: JSON.stringify(body) })
  const params = new URLSearchParams(Object.entries(body).map(([key, value]) => [key, String(value)]))
  return request<MemberList>(`/admin/members?${params}`)
}

/** 14-9 회원 상세. 탈퇴, 관리자, 없는 번호는 모두 404 */
export async function getMember(id: number): Promise<MemberDetail> {
  return request<MemberDetail>(`/admin/members/${id}`)
}

export type ManagerCounts = Record<AdminRole, number>

export interface Manager {
  id: number
  nickname: string
  email: string
  admin_role: AdminRole
  last_login: string | null
  /** 지정 기록이 없으면 null */
  role_assigned_at: string | null
  role_version: number
  deletion_request_id: number | null
}

export interface ManagerList {
  items: Manager[]
  next_cursor: number | null
  manager_counts: ManagerCounts
  /** 막힌 계정에 역할이 남은 수 (0이 아니면 점검) */
  inactive_manager_count: number
}

/** 14-10 관리자 목록과 역할별 인원 */
export async function listManagers(role: AdminRole | null, cursor?: number | null): Promise<ManagerList> {
  const params = new URLSearchParams()
  if (role) params.set('role', role)
  if (cursor) params.set('cursor', String(cursor))
  return request<ManagerList>(`/admin/managers?${params}`)
}

// ─────────────────────────────────────────────
// 14-11, 14-12 관리자 지정, 변경, 회수와 이력 (총괄만)
// ─────────────────────────────────────────────

/** 총괄은 이 API로 줄 수 없음 */
export type AssignableRole = Exclude<AdminRole, 'SUPER_ADMIN'>
export type RoleChangeReason = 'ASSIGN' | 'DUTY_CHANGE' | 'REVOKE' | 'DELETION_REQUEST'

export interface RoleChangeBody {
  /** null은 회수 (일반 회원) */
  new_role: AssignableRole | null
  expected_role: AdminRole | null
  expected_version: number
  reason_code: RoleChangeReason
  /** 총괄 본인 비밀번호. 이 요청에만 쓰고 저장하지 않음 */
  current_password: string
}

/** code로 가름. retryAfter는 REAUTH_LOCKED일 때 남은 초 */
export class RoleChangeError extends ApiError {
  retryAfter: number
  constructor(status: number, detail: string, code: string | null, retryAfter = 0) {
    super(status, detail, code)
    this.retryAfter = retryAfter
  }
}

export async function changeAdminRole(memberId: number, body: RoleChangeBody): Promise<void> {
  const res = await apiFetch(`/admin/members/${memberId}/admin-role`, { method: 'PATCH', body: JSON.stringify(body) })
  if (res.ok) return
  const extra = (await res.clone().json().catch(() => null)) as { retry_after?: number } | null
  const error = await toApiError(res)
  throw new RoleChangeError(error.status, error.message, error.code, extra?.retry_after)
}

export interface RoleEvent {
  id: number
  actor_id: number
  target_id: number
  old_role: AdminRole | null
  new_role: AdminRole | null
  reason_code: RoleChangeReason
  changed_at: string
}

export interface RoleEventList {
  items: RoleEvent[]
  next_cursor: number | null
}

/** 14-12 최근 변경순 */
export async function listRoleEvents(cursor?: number | null): Promise<RoleEventList> {
  return request<RoleEventList>(`/admin/manager-role-events${cursor ? `?cursor=${cursor}` : ''}`)
}

// ─────────────────────────────────────────────
// 14-13 운영진 접속기록 (총괄만)
// ─────────────────────────────────────────────

/** 서버 AdminAction과 같은 이름 (app/models/admin_access_logs.py) */
export type AdminAction =
  | 'GET_SUMMARY'
  | 'GET_USAGE'
  | 'LIST_MEALS'
  | 'PUT_MEAL_LABEL'
  | 'LIST_FOOD_CANDIDATES'
  | 'PUT_FOOD_CANDIDATE'
  | 'LIST_DELETION_REQUESTS'
  | 'PROCESS_DELETION_REQUEST'
  | 'RESOLVE_MAIL_CHECK'
  | 'LIST_MEMBERS'
  | 'SEARCH_MEMBERS'
  | 'GET_MEMBER'
  | 'LIST_MANAGERS'
  | 'CHANGE_ADMIN_ROLE'
  | 'LIST_ROLE_EVENTS'
  | 'LIST_ACCESS_LOGS'

export interface AccessLog {
  id: number
  /** 요청한 사람. 권한이 없어 막힌 회원일 수도 있음 */
  user_id: number
  target_id: number | null
  action: AdminAction
  ip: string | null
  /** null이면 결과를 모름 */
  status_code: number | null
  created_at: string
}

export interface AccessLogList {
  items: AccessLog[]
  next_cursor: number | null
}

/** 날짜는 한국 날짜 YYYY-MM-DD, 양 끝 포함 */
export interface AccessLogQuery {
  user_id?: number
  date_from?: string
  date_to?: string
}

/** 14-13 최신부터. 이 목록을 본 것도 기록에 남음 */
export async function listAccessLogs(query: AccessLogQuery, cursor?: number | null): Promise<AccessLogList> {
  const entries = Object.entries(cursor ? { ...query, cursor } : query)
  const params = new URLSearchParams(entries.map(([key, value]) => [key, String(value)]))
  return request<AccessLogList>(`/admin/access-logs?${params}`)
}
