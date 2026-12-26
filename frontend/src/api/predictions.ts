// frontend/src/api/predictions.ts
// api.md 5장: 5-2 최근 예측(GET /risk-predictions/latest), 5-3 예측 상세(GET /risk-predictions/{id})
// 필드 이름·null 규칙은 서버 views.py(summarize_row·build_detail) 그대로. 화면은 predictionsApi.ts를 통해 부름.

import { apiFetch, toApiError } from './client'
import type { Disease } from './healthProfiles'

export type { Disease }
export type RiskLevel = 'LOW' | 'CAUTION' | 'HIGH'
export type PredictionMethod = 'MODEL' | 'CHECKUP_CRITERIA'
export type SkippedReason = 'PREGNANT' | 'AGE_OUT_OF_RANGE'

/**
 * 건강 나이 (5-2·5-3, #102). decade와 out_of_range는 둘 중 하나만 값이 있음.
 * 행 자체가 null인 경우(api.md 5-2): 기준표 행, 모델 JSON의 means_by_sex를 못 읽음,
 * model_version이 지금 모델과 다르고 그 버전 보관 파일(model_files/archive/)도 없음
 */
export interface HealthAge {
  decade: number | null // 40 = "40대 수준"
  actual_age: number // 예측할 때 만 나이
  out_of_range: 'BELOW' | 'ABOVE' | null // BELOW = 30세 미만, ABOVE = 69세 초과
}

/** 5-2 predictions 한 줄. 서버는 당뇨 → 고혈압, MODEL → 기준표 순서로 줌 (화면 순서는 prediction/view.ts에서 정함) */
export interface LatestPrediction {
  id: number
  disease: Disease
  method: PredictionMethod
  score: number | null // 기준표 행은 null
  level: RiskLevel
  checkup_record_id?: number // 기준표 행에만 있음
  health_age: HealthAge | null // 모든 행에 키가 있음 (기준표 행은 항상 null)
  created_at: string
}

export interface MetabolicSyndrome {
  status: 'MET' | 'NOT_MET' | 'UNKNOWN'
  met_count: number
  missing: string[] // 값이 없어 판단 못 한 기준 (예: triglyceride, hdl_cholesterol)
}

/** 혈압 구간 (api.md 5-1, 서버 checkup_bands.py). ELEVATED = 주의혈압, PRE = 고혈압 전단계, SEVERE = 180 또는 120 이상 */
export type BloodPressureBand = 'LOW' | 'NORMAL' | 'ELEVATED' | 'PRE' | 'HIGH' | 'SEVERE'
/** 공복혈당·당화혈색소 구간. PRE = 당뇨 전단계, HIGH = 당뇨 범위 */
export type GlucoseBand = 'LOW' | 'NORMAL' | 'PRE' | 'HIGH'

/**
 * 5-2 checkup_bands (12/1 팀 결정, #205). 넣은 검진 값마다 구간 코드, 안 넣은 값은 null.
 * 기준값은 서버 한 곳에만 있고 화면은 코드에 문구만 붙임 (labels.ts).
 * 유효한 검진이 없거나(오늘 기준 1년) 임신 중이면 null. 진단 "예"·나이 범위 밖도 줌
 */
export interface CheckupBands {
  checked_on: string // 가장 최근 검진 날짜 (같은 날 기록은 서버가 합침)
  bands_version: string
  blood_pressure: {
    band: BloodPressureBand // 넣은 쪽 값의 구간 중 높은 쪽
    systolic_bp: BloodPressureBand | null
    diastolic_bp: BloodPressureBand | null
  } | null
  fasting_glucose: GlucoseBand | null
  hba1c: GlucoseBand | null
}

/** 5-2 응답 */
export interface LatestPredictionsResponse {
  health_profile_id: number
  predictions: LatestPrediction[]
  managed_diseases: Disease[] // 진단 "예" → 예측 안 함
  skipped_reason: SkippedReason | null
  metabolic_syndrome: MetabolicSyndrome | null // 유효한 검진이 없거나 임신 중이면 null
  checkup_bands?: CheckupBands | null // #205 전 서버 응답엔 키가 없음 → null과 같게
}

/**
 * 요인 (5-3). UP = 위험을 높이는 쪽.
 * years: 같은 성별 평균인 사람보다 건강 나이를 몇 살 올리거나 내리는지 (정수, 0살은 서버가 뺌, #114·#121).
 *        means_by_sex를 못 쓰거나 예전 모델 행이면 null(방향만) → 화면은 숫자를 숨김. 예전 응답처럼 키가 없을 수도 있음
 */
export interface Factor {
  feature: string // bmi · father_diabetes_history … (모르는 값은 화면에서 건너뜀)
  direction: 'UP' | 'DOWN'
  years?: number | null
}

export interface ChangedInput {
  feature: string
  before: number | boolean | null
  after: number | boolean | null
}

export interface PreviousPrediction {
  id: number
  score: number | null
  level: RiskLevel
  created_at: string
  // 직전 응답을 지금 나이, 지금 모델로 다시 계산해 비교 (api.md 5-3, #271). 화면 문구는 이것으로만 정함
  comparable_score: number | null
  change: 'UP' | 'DOWN' | 'SAME' | null
}

interface PredictionDetailBase {
  id: number
  disease: Disease
  level: RiskLevel
  model_version: string | null
  created_at: string
}

/** 5-3 모델 행. 직전 예측이 없으면 changed_inputs·previous는 null */
export interface ModelPredictionDetail extends PredictionDetailBase {
  method: 'MODEL'
  score: number
  factors: Factor[] // 0~3개
  changed_inputs: ChangedInput[] | null
  previous: PreviousPrediction | null
  health_age: HealthAge | null
}

/** 5-3 기준표 행. 판정에 쓴 수치와 검진 날짜 (views.py: 최상위 키 used_values·checked_on) */
export interface CheckupPredictionDetail extends PredictionDetailBase {
  method: 'CHECKUP_CRITERIA'
  score: null
  factors: null
  changed_inputs: null
  previous: null
  health_age: null
  used_values: Record<string, number>
  checked_on: string | null
}

export type PredictionDetail = ModelPredictionDetail | CheckupPredictionDetail

async function request<T>(path: string): Promise<T> {
  const res = await apiFetch(path)
  if (!res.ok) throw await toApiError(res) // 5-2: 설문 없음 404 / 5-3: 남의 것·없는 id 404
  return (await res.json()) as T
}

/** 5-2 최근 예측. 설문이 없으면 404 ApiError */
export function getLatestPredictions(): Promise<LatestPredictionsResponse> {
  return request<LatestPredictionsResponse>('/risk-predictions/latest')
}

/**
 * 5-5 다시 계산 (S-09 예측 실패 화면). 요청 본문 없음.
 * 200 본문(3-1 예측 필드와 같은 모양)은 쓰지 않음: 200·409 모두 화면이 5-2를 다시 부름.
 * 409 이미 계산됨 · 503 또 실패 · 404 설문 없음 → ApiError
 */
export async function retryPredictions(): Promise<void> {
  const res = await apiFetch('/risk-predictions/retry', { method: 'POST' })
  if (!res.ok) throw await toApiError(res)
}

/** 5-3 예측 상세 */
export function getPrediction(id: number): Promise<PredictionDetail> {
  return request<PredictionDetail>(`/risk-predictions/${encodeURIComponent(String(id))}`)
}

/** 5-4 바꿔 볼 수 있는 습관 (체중, 음주, 흡연만) */
export type SimulationChanges = Partial<Record<'weight_kg' | 'alcohol_frequency' | 'alcohol_amount' | 'smoking_current' | 'heated_tobacco', number>>

export interface SimulationResult {
  disease: Disease
  before: { score: number; level: RiskLevel }
  after: { score: number; level: RiskLevel }
}

/** 5-4 습관 시뮬레이션. 저장하지 않음 */
export async function simulateHabits(changes: SimulationChanges): Promise<SimulationResult[]> {
  const res = await apiFetch('/risk-predictions/simulate', { method: 'POST', body: JSON.stringify({ changes }) })
  if (!res.ok) throw await toApiError(res)
  return ((await res.json()) as { results: SimulationResult[] }).results
}
