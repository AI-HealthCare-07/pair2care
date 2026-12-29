// frontend/src/api/meals.ts
// api.md 10장 (식단 — meals, foods) 기준. 필드명은 서버 응답 그대로 snake_case.
import { apiFetch } from './client'

// ─────────────────────────────────────────────
// 공통 타입
// ─────────────────────────────────────────────

export type MealStatus = 'PENDING' | 'PROCESSING' | 'COMPLETED' | 'FAILED'
export type MealCategory = 'MEAL' // 1차는 식사만
export type ServingUnit = 'G' | 'ML'
/** 먹은 양 선택지 (10-5: 이 값만 허용, 2·3인분은 12/17 추가) */
export const PORTIONS = [0.5, 1.0, 1.5, 2.0, 3.0] as const
export type Portion = (typeof PORTIONS)[number]

/** 영양값. 식약처 값이 없는 항목은 null → 화면은 "정보 없음" (예: 닭개장 탄수화물·지방) */
export interface Nutrients {
  kcal: number | null
  carbs_g: number | null
  sugar_g: number | null
  sodium_mg: number | null
  protein_g: number | null
  fat_g: number | null
}

/** 같이 먹은 밥과 반찬 (각각 1인분). kcal은 저장할 때 값 */
export interface ExtraFood {
  food_id: number
  name: string
  kcal: number | null
}

/** 서버 에러 본문 (503·429·422·409 등 공통) */
export interface ApiErrorBody {
  detail: string
  /** 10-1, 10-6의 503 MEAL_QUEUE_FAILED에만 있음. 분석 등록만 실패했고 기록은 이미 생김 */
  meal_id?: number
}

/**
 * apiFetch는 4xx/5xx여도 throw하지 않고 Response를 돌려줌 → 여기서 에러로 바꿈.
 * 화면은 status로 분기 (503 큐 실패 · 429 3번 초과 · 409 분석 중/상태 아님 · 413 크기 초과 등)
 */
export class MealApiError extends Error {
  status: number
  /** 오류지만 기록은 이미 생긴 경우의 식단 번호 → 다시 올리면 두 개가 됨 */
  savedMealId?: number
  constructor(status: number, detail: string, savedMealId?: number) {
    super(detail)
    this.name = 'MealApiError'
    this.status = status
    this.savedMealId = savedMealId
  }
}

/**
 * 식단 API(10-x)가 서버에 아직 없으면 목록 조회도 404 → 화면은 "준비 중"으로 보여 줌 (12/4 운영 확인).
 * 10-3 목록은 데이터가 없어도 200 + 빈 목록이라, 404는 라우터가 없다는 뜻으로만 씀.
 * 405는 넣지 않음: POST /meals(올리기)는 되고 GET 목록만 없을 때라(12/15 운영), 준비 중으로 보면 올리기까지 막힘.
 * 이때 목록 오류 줄은 errorText가 "아직 준비 중인 기능이에요"로 바꿔 보여 줌
 */
export function isMealFeatureMissing(err: unknown): boolean {
  return err instanceof MealApiError && err.status === 404
}

const DEFAULT_ERROR_TEXT = '요청을 처리하지 못했어요.'
const NOT_READY_TEXT = '아직 준비 중인 기능이에요. 조금만 기다려 주세요.'
const HANGUL = /[가-힣]/

/**
 * 화면에 보여 줄 오류 문구. 우리 서버가 쓴 detail은 한글이라 그대로 쓰고,
 * 한글이 없으면 FastAPI 기본 문구("Not Found", "Method Not Allowed" 등)라 사용자 문구로 바꿈 (12/15 운영)
 */
function errorText(status: number, detail: string | null): string {
  if (detail && HANGUL.test(detail)) return detail
  if (status === 404 || status === 405) return NOT_READY_TEXT
  return DEFAULT_ERROR_TEXT
}

export async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const res = await apiFetch(path, options)
  if (!res.ok) {
    let detail: string | null = null
    let savedMealId: number | undefined
    try {
      const body = (await res.json()) as Partial<ApiErrorBody>
      // 422(검증 오류)는 detail이 배열일 수 있어서 문자열일 때만 사용
      if (typeof body.detail === 'string') detail = body.detail
      if (typeof body.meal_id === 'number') savedMealId = body.meal_id
    } catch {
      // 본문이 JSON이 아니면 기본 문구
    }
    throw new MealApiError(res.status, errorText(res.status, detail), savedMealId)
  }
  if (res.status === 204) return undefined as T
  return (await res.json()) as T
}

// ─────────────────────────────────────────────
// 10-1 · 10-6 사진 올리기 / 다시 분류
// ─────────────────────────────────────────────

export interface MealTaskResponse {
  meal_id: number
  task_id: string
  /** 보통 PENDING. 큐 응답만 잃고 워커가 먼저 가져간 경우엔 지금 상태 (api.md 10-1) */
  status: MealStatus
}

/** 10-1 POST /meals (multipart). 202 + task_id. 503이면 task_id 없음 → SSE 기다리지 않음 */
export async function uploadMeal(image: File, eatenAt?: string): Promise<MealTaskResponse> {
  const form = new FormData()
  form.append('image', image)
  if (eatenAt) form.append('eaten_at', eatenAt)
  // apiFetch가 FormData면 Content-Type을 건드리지 않음 (boundary는 브라우저가 붙임)
  return request<MealTaskResponse>('/meals', { method: 'POST', body: form })
}

/** 10-6 POST /meals/{id}/retry. FAILED일 때만. 409(상태 아님) · 429(3번 초과) · 503(큐 실패) */
export async function retryMeal(id: number): Promise<MealTaskResponse> {
  return request<MealTaskResponse>(`/meals/${id}/retry`, { method: 'POST' })
}

// ─────────────────────────────────────────────
// 10-2 분류 결과 알림 (공통 SSE 12-6의 task 이벤트)
// ─────────────────────────────────────────────

/** SSE는 공통 훅에서 받음. 식단 화면은 task_type === 'MEAL_CLASSIFY'만 처리 */
export interface MealTaskEvent {
  task_id: string
  task_type: 'MEAL_CLASSIFY'
  target_id: number // meals.id
  status: 'COMPLETED' | 'FAILED'
}

// ─────────────────────────────────────────────
// 10-3 하루 식단 목록
// ─────────────────────────────────────────────

export interface FoodRef {
  id: number
  name: string // DB 이름 (예: 김치순두부_해물)
  model_label: string | null // 분류 모델 이름 (예: 순두부찌개). 검색용 음식은 null → 화면 이름은 foodName()
}

export interface MealListItem {
  id: number
  image_url: string
  eaten_at: string // ISO 8601, +09:00
  status: MealStatus
  food: FoodRef | null
  portion: Portion
  nutrients: Nutrients | null // 밥과 반찬까지 더한 값
  extra_foods?: ExtraFood[] // 옛 서버 응답에는 없음 (12/24)
}

export interface MealListResponse {
  date: string // YYYY-MM-DD (KST)
  items: MealListItem[]
  daily_total: Nutrients // 음식을 고른 식단 전체 합 (하루 요약용, level 없음)
}

/** 10-3 GET /meals?date=YYYY-MM-DD. eaten_at 순, 커서 없음 */
export async function listMeals(date: string): Promise<MealListResponse> {
  return request<MealListResponse>(`/meals?date=${encodeURIComponent(date)}`)
}

// ─────────────────────────────────────────────
// 10-4 식단 한 건 / 10-5 고르기
// ─────────────────────────────────────────────

/** 후보마다 foods의 1인분 값이 붙어서 옴 → "1인분 797mL · 390kcal" 표시용 */
export interface MealCandidate {
  food_id: number
  model_label: string
  name: string
  score: number // 0~1, 소수 셋째 자리
  serving_size: number
  serving_unit: ServingUnit
  kcal: number | null
}

/** 고른 음식 요약 (고르기 전엔 meal.food === null) */
export interface MealFood {
  id: number
  name: string
  model_label: string | null
  serving_size: number
  serving_unit: ServingUnit
}

export type FeedbackKey = 'sodium_mg' | 'sugar_g' | 'carbs_g'
export type FeedbackLevel = 'OK' | 'MEAL_HIGH' | 'DAILY_OVER'

export interface FeedbackItem {
  key: FeedbackKey
  // 해당 영양값이 null이면 아래 값은 모두 null (level 포함)
  meal_value: number | null
  meal_percent: number | null // 이 끼니 ÷ 하루 기준치 × 100
  running_total: number | null // 이 끼니까지 누적
  daily_reference: number
  percent: number | null // running_total ÷ 하루 기준치 × 100
  level: FeedbackLevel | null
}

export interface MealFeedback {
  basis: string // "2,000kcal 기준, 기록한 끼니 기준"
  focus: FeedbackKey[] // 설문 진단 "예"만. 진단 없으면 []
  watch: FeedbackKey[] // 진단 없이 최근 예측(90일) 주의·높음인 질환 항목. focus에 있는 건 빠짐, 임신이면 [] (약한 표시만)
  notice: string | null // 임신 중이면 안내 문구 (focus·watch는 [])
  items: FeedbackItem[]
}

export interface MealDetail {
  id: number
  image_url: string
  eaten_at: string
  category: MealCategory
  status: MealStatus
  retry_count: number
  model_version: string | null
  candidates: MealCandidate[] | null // COMPLETED일 때만 5개, 그 전·FAILED면 null, 음식 사진이 아닌 것 같으면 []
  is_food_suspect: boolean // 음식 사진이 아닌 것 같음 (12/23). 음식을 고른 뒤에도 그대로
  food: MealFood | null
  portion: Portion
  nutrients: Nutrients | null // 고른 음식 × 인분 + 밥과 반찬
  extra_foods?: ExtraFood[] // 없으면 []. 옛 서버 응답에는 없음 → 화면은 밥과 반찬 칸을 숨김 (12/24)
  feedback: MealFeedback | null // 음식을 고른 뒤에만
  created_at: string
  updated_at: string
}

/** 10-4 GET /meals/{id} */
export async function getMeal(id: number): Promise<MealDetail> {
  return request<MealDetail>(`/meals/${id}`)
}

/** 10-5 요청 본문. 보낸 필드만 바뀜 */
export interface UpdateMealBody {
  food_id?: number
  portion?: Portion
  eaten_at?: string
  extra_food_ids?: number[] // 같이 먹은 밥과 반찬. 생략하면 그대로, []면 비움
}

/**
 * 10-5 PATCH /meals/{id}. 응답은 10-4와 같은 형식 (food·nutrients·feedback 채워짐)
 * 400(음식 먼저, 미래 시각) · 404(없는 음식) · 409(분석 중) · 422(portion 값, 밥과 반찬 중복이나 6개 초과)
 */
export async function updateMeal(id: number, body: UpdateMealBody): Promise<MealDetail> {
  return request<MealDetail>(`/meals/${id}`, { method: 'PATCH', body: JSON.stringify(body) })
}

// ─────────────────────────────────────────────
// 10-7 삭제
// ─────────────────────────────────────────────

/** 10-7 DELETE /meals/{id} → 204. 분석 중에도 가능 */
export async function deleteMeal(id: number): Promise<void> {
  await request<void>(`/meals/${id}`, { method: 'DELETE' })
}

// ─────────────────────────────────────────────
// 10-8 음식 목록·검색
// ─────────────────────────────────────────────

export interface Food {
  id: number
  name: string
  model_label: string | null // 검색으로만 고르는 음식은 null
  serving_size: number
  serving_unit: ServingUnit
  kcal: number | null
  carbs_g: number | null
  sugar_g: number | null
  sodium_mg: number | null
  protein_g: number | null
  fat_g: number | null
}

/** 10-8 GET /foods?q=. q 없으면 전부(분류 18종 + 검색용 음식), 있으면 name·model_label 부분 일치 */
export async function listFoods(q?: string): Promise<Food[]> {
  const query = q ? `?q=${encodeURIComponent(q)}` : ''
  const data = await request<{ items: Food[] }>(`/foods${query}`)
  return data.items
}
