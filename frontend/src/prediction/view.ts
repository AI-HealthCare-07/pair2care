// frontend/src/prediction/view.ts
// 5-2 응답 → S-09가 그릴 화면 상태. 화면 컴포넌트는 이 결과만 보고 그림 (API 규칙 해석은 여기 한 곳에서).

import { ApiError } from '../api/client'
import type {
  BloodPressureBand,
  CheckupBands,
  Disease,
  Factor,
  GlucoseBand,
  LatestPrediction,
  LatestPredictionsResponse,
  MetabolicSyndrome,
  RiskLevel,
  SkippedReason,
} from '../api/predictions'
import type { CheckupKey } from '../checkup/checkupFields'
import {
  bloodPressureText,
  DISEASE_ORDER,
  GLUCOSE_BAND_TEXT,
  factorText,
  LEVEL_MESSAGE,
  HIGH_MESSAGE_WITH_NORMAL_CHECKUP,
  METABOLIC_CRITERION_LABEL,
  type MetabolicStatus,
  yearsSpoken,
  yearsText,
} from './labels'

/**
 * 질환 카드의 S-07 링크. focus = S-07에서 바로 갈 입력칸 (#153 ?focus=)
 *  - NONE: 유효한 검진이 없음(checkup_bands null = 검진 없음 또는 오늘 기준 1년 지남), 또는 그 질환 값을 하나도 안 넣음 → 그 질환 첫 칸
 *  - MORE: 그 질환 값을 일부 넣었고, PRE 이상이 없고 빠진 항목이 있음 (api.md 5-1, ①)
 */
export interface CheckupPrompt {
  kind: 'NONE' | 'MORE'
  focus: CheckupKey
}

/** 검진 줄 한 줄 (api.md 5-1 검진 줄 문구). tone = 글자색 (정상 LOW 색, 낮음·주의혈압·전단계 CAUTION 색, 질환 범위·매우 높음 HIGH 색) */
export interface CheckupLine {
  text: string
  tone: RiskLevel
}

export type DiseaseCard =
  | {
      kind: 'RESULT'
      disease: Disease
      model: LatestPrediction
      checkup: LatestPrediction | null // 기준표 행. checkup_bands가 null이면(1년 넘은 검진) 있어도 null로 둠
      lines: CheckupLine[] // 넣은 검진 값마다 한 줄 (checkup_bands)
      showAdvice: boolean // 병원 권유 줄
      prompt: CheckupPrompt | null
    }
  | { kind: 'MANAGED'; disease: Disease; lines: CheckupLine[] } // 진단 "예" → 예측 안 함. 검진 줄만 (#203, 병원 권유·링크 없음)
  | { kind: 'MISSING'; disease: Disease } // 관리 중도 아닌데 모델 행이 없음 (그 질환만 예측 실패)

/** 일반 안내(나이 범위 밖)에 붙는 검진 카드. 임신 중은 항상 null (api.md 5-1) */
export interface GeneralCheckup {
  checkedOn: string
  lines: CheckupLine[] // 고혈압 → 당뇨 순서
  showAdvice: boolean
}

export type PredictionView =
  | { kind: 'GENERAL'; reason: SkippedReason; isDiagnosed: boolean; checkup: GeneralCheckup | null; metabolic: MetabolicView | null } // M04-b 일반 안내
  | { kind: 'FAILED' } // 예측 실패: 5-2를 다시 불러도 그대로라 "다시 계산"(5-5) 버튼
  | { kind: 'RESULT'; cards: DiseaseCard[]; metabolic: MetabolicView | null; checkedOn: string | null } // M04

const BLOOD_PRESSURE_TONE: Record<BloodPressureBand, RiskLevel> = {
  LOW: 'CAUTION',
  NORMAL: 'LOW',
  ELEVATED: 'CAUTION',
  PRE: 'CAUTION',
  HIGH: 'HIGH',
  SEVERE: 'HIGH',
}

const GLUCOSE_TONE: Record<GlucoseBand, RiskLevel> = { LOW: 'CAUTION', NORMAL: 'LOW', PRE: 'CAUTION', HIGH: 'HIGH' }

/** 그 질환의 검진 줄. 고혈압 = 혈압 한 줄(band), 당뇨 = 넣은 값마다 (공복혈당 → 당화혈색소). 안 넣은 값은 말하지 않음 */
export function checkupLines(disease: Disease, bands: CheckupBands | null): CheckupLine[] {
  if (!bands) return []
  if (disease === 'HYPERTENSION') {
    const bp = bands.blood_pressure
    return bp ? [{ text: bloodPressureText(bp), tone: BLOOD_PRESSURE_TONE[bp.band] }] : []
  }
  const lines: CheckupLine[] = []
  for (const key of ['fasting_glucose', 'hba1c'] as const) {
    const band = bands[key]
    if (band) lines.push({ text: GLUCOSE_BAND_TEXT[key][band], tone: GLUCOSE_TONE[band] })
  }
  return lines
}

/** 혈압이 매우 높음(180 또는 120 이상). 이 줄은 모델 단계와 상관없이 항상 보임 (api.md 5-1, 12/1) */
export function isSevere(bands: CheckupBands | null): boolean {
  return bands?.blood_pressure?.band === 'SEVERE'
}

/**
 * 건강 나이 아래 회색 줄("검진 수치는 안 들어가요")을 띄울지. 검진 줄이 같이 보일 때만 (헷갈림 방지, 11/30 합의).
 * #211부터 기준표 행 없이 bands만으로도 검진 줄이 나와서(① 수축기만 넣음) 기준표 행 유무가 아니라 검진 줄 유무로 봄 (#211 성은 님 리뷰).
 * 건강 나이 줄 자체가 숨겨지면 같이 숨김(화면에서 처리).
 */
export function showsSurveyOnlyNote(card: Extract<DiseaseCard, { kind: 'RESULT' }>): boolean {
  return card.lines.length > 0
}

/**
 * 60대 안내 줄을 띄울지: 모델 결과 카드 중 하나라도 예측할 때 만 나이가 60~69세면 (SIXTIES_NOTICE).
 * shortcut: 나이는 모델 행의 health_age.actual_age로 봄. health_age가 null인 행(예전 버전 보관 파일 없음)은 안내 없이 넘어감
 */
export function showsSixtiesNotice(view: PredictionView): boolean {
  if (view.kind !== 'RESULT') return false
  return view.cards.some((c) => {
    const age = c.kind === 'RESULT' ? c.model.health_age?.actual_age : undefined
    return age !== undefined && age >= 60 && age <= 69
  })
}

/**
 * 국건영 출처 줄(KNHANES_SOURCE_NOTICE)을 띄울지: 모델로 계산한 결과 카드가 하나라도 있을 때만.
 * 두 질환 다 관리 중이면 화면은 RESULT여도 모델 값이 없어서 뺌 (#399 리뷰, 챗봇 위험도 설명도 결과가 있을 때만 붙임)
 */
export function showsSourceNotice(view: PredictionView): boolean {
  return view.kind === 'RESULT' && view.cards.some((c) => c.kind === 'RESULT')
}

/**
 * 병원 권유 "보건소나 병원에서 한 번 확인해 보길 권해요" (api.md 5-1)
 *  - 그 질환 기준표 level이 CAUTION·HIGH일 때 (넣은 값 중 하나라도 전단계 이상)
 *  - 모델도 HIGH면 단계 한 줄과 같은 말이라 생략 (#157)
 *  - 고혈압이 SEVERE면 "가능한 빨리 진료를 받아 보세요"가 이미 있어서 생략 (더 약한 권유가 뒤에 붙지 않게, #208 리뷰)
 */
export function shouldShowAdvice(
  disease: Disease,
  criteria: LatestPrediction | null,
  modelLevel: RiskLevel | null,
  bands: CheckupBands | null,
): boolean {
  if (!criteria || criteria.level === 'LOW') return false
  if (modelLevel === 'HIGH') return false
  return !(disease === 'HYPERTENSION' && isSevere(bands))
}

/**
 * 판단 순서
 *  1. skipped_reason(임신·나이 범위 밖) → 일반 안내. 나이 범위 밖은 검진 줄·대사증후군도 (#203), 임신 중은 없음
 *  2. predictions·managed_diseases 둘 다 비어 있음 → 예측 실패 (현영 님 11/25 규칙)
 *  3. 그 외 → 질환별 카드 (고혈압 → 당뇨). 질환마다 결과 / 관리 중 / 계산 못 함
 *
 * 기준표 행과 checkup_bands는 한쪽만 올 수 있어서 따로 봄 (12/1 현영 님):
 *  ① bands만: 넣은 값이 정상 쪽이고 항목이 빠짐 → 검진 줄 + S-07 "더 넣기" 링크 (링크는 bands로만 정함)
 *  ② 기준표 행만(bands null): 설문 땐 1년 안이었지만 오늘은 1년 넘은 검진 → 그 행을 쓰지 않음
 *     ("최근 검진" 문장·병원 권유가 1년 넘은 검진에 붙지 않게, api.md 5-1)
 */
export function buildPredictionView(latest: LatestPredictionsResponse): PredictionView {
  const bands = latest.checkup_bands ?? null
  const criteriaOf = (disease: Disease): LatestPrediction | null =>
    bands ? (latest.predictions.find((p) => p.disease === disease && p.method === 'CHECKUP_CRITERIA') ?? null) : null

  if (latest.skipped_reason) {
    const isDiagnosed = latest.managed_diseases.length > 0
    if (latest.skipped_reason === 'PREGNANT') return { kind: 'GENERAL', reason: 'PREGNANT', isDiagnosed, checkup: null, metabolic: null }
    return {
      kind: 'GENERAL',
      reason: latest.skipped_reason,
      isDiagnosed,
      checkup: generalCheckup(bands, criteriaOf),
      metabolic: metabolicView(latest.metabolic_syndrome),
    }
  }
  if (latest.predictions.length === 0 && latest.managed_diseases.length === 0) return { kind: 'FAILED' }

  const cards = DISEASE_ORDER.map((disease): DiseaseCard => {
    const lines = checkupLines(disease, bands)
    if (latest.managed_diseases.includes(disease)) return { kind: 'MANAGED', disease, lines }
    const model = latest.predictions.find((p) => p.disease === disease && p.method === 'MODEL')
    if (!model) return { kind: 'MISSING', disease }
    const checkup = criteriaOf(disease)
    return {
      kind: 'RESULT',
      disease,
      model,
      checkup,
      lines,
      showAdvice: shouldShowAdvice(disease, checkup, model.level, bands),
      prompt: checkupPrompt(disease, bands),
    }
  })
  return { kind: 'RESULT', cards, metabolic: metabolicView(latest.metabolic_syndrome), checkedOn: bands?.checked_on ?? null }
}

function generalCheckup(bands: CheckupBands | null, criteriaOf: (disease: Disease) => LatestPrediction | null): GeneralCheckup | null {
  if (!bands) return null
  const lines = DISEASE_ORDER.flatMap((disease) => checkupLines(disease, bands))
  if (lines.length === 0) return null
  const showAdvice = DISEASE_ORDER.some((disease) => shouldShowAdvice(disease, criteriaOf(disease), null, bands))
  return { checkedOn: bands.checked_on, lines, showAdvice }
}

const PRE_OR_ABOVE: ReadonlySet<string> = new Set(['PRE', 'HIGH', 'SEVERE'])

/**
 * 결과 카드의 S-07 링크 (api.md 5-1, #208 e986838). 기준표 행 유무가 아니라 checkup_bands로 정함
 *  - bands null → 유효한 검진 없음 → NONE (고혈압 수축기 / 당뇨 공복혈당)
 *  - 그 질환 값이 하나도 없음(예: 혈당만 넣은 분의 고혈압 카드) → NONE, 같은 첫 칸
 *  - 그 질환 넣은 값에 PRE 이상이 없고 빠진 항목이 있으면 → MORE, 빠진 칸으로 (혈압·혈당 모두)
 *    고혈압: 수축기가 없으면 수축기, 아니면 이완기 / 당뇨: 공복혈당이 없으면 공복혈당, 아니면 당화혈색소
 *  - 그 외(다 넣음, 또는 PRE 이상이 있어 판정됨) → 링크 없음
 */
export function checkupPrompt(disease: Disease, bands: CheckupBands | null): CheckupPrompt | null {
  if (!bands) return { kind: 'NONE', focus: disease === 'HYPERTENSION' ? 'systolic_bp' : 'fasting_glucose' }
  const [first, second] =
    disease === 'HYPERTENSION'
      ? [bands.blood_pressure?.systolic_bp ?? null, bands.blood_pressure?.diastolic_bp ?? null]
      : [bands.fasting_glucose, bands.hba1c]
  // 그 질환 값을 하나도 안 넣었으면 "더 입력"보다 "넣으면"이 맞음 (#211 지연 님 리뷰: 혈당만 넣은 분의 고혈압 카드)
  if (first === null && second === null) return { kind: 'NONE', focus: disease === 'HYPERTENSION' ? 'systolic_bp' : 'fasting_glucose' }
  const missing = first === null || second === null
  const preOrAbove = [first, second].some((band) => band !== null && PRE_OR_ABOVE.has(band))
  if (!missing || preOrAbove) return null
  if (disease === 'HYPERTENSION') return { kind: 'MORE', focus: first === null ? 'systolic_bp' : 'diastolic_bp' }
  return { kind: 'MORE', focus: first === null ? 'fasting_glucose' : 'hba1c' }
}

/** 대사증후군 기준 이름(서버 criteria.py) → S-07 입력칸. 혈압은 수축기·이완기가 한 줄이라 수축기 */
const METABOLIC_CRITERION_FIELD: Record<string, CheckupKey> = {
  waist: 'waist_cm',
  triglyceride: 'triglyceride',
  hdl_cholesterol: 'hdl_cholesterol',
  blood_pressure: 'systolic_bp',
  fasting_glucose: 'fasting_glucose',
}

export interface MetabolicView {
  status: MetabolicStatus
  metCount: number
  missingLabels: string[] // 화면 이름 (중성지방·HDL), 모르는 기준 이름은 뺌
  focus: CheckupKey | null // 판단 어려움일 때만 첫 빠진 칸으로 (해당·해당 아님은 링크 없음)
}

/** 5-2 metabolic_syndrome → 카드. null(유효한 검진 없음)이면 카드 숨김 (wireframe.md S-09) */
export function metabolicView(metabolic: MetabolicSyndrome | null): MetabolicView | null {
  if (!metabolic) return null
  const known = metabolic.missing.filter((name) => name in METABOLIC_CRITERION_FIELD)
  return {
    status: metabolic.status,
    metCount: metabolic.met_count,
    missingLabels: known.map((name) => METABOLIC_CRITERION_LABEL[name]),
    focus: metabolic.status === 'UNKNOWN' && known.length > 0 ? METABOLIC_CRITERION_FIELD[known[0]] : null,
  }
}

/**
 * 모델 단계 한 줄. 같은 질환 검진 기준표와 엇갈릴 때만 바뀜:
 *  - 모델 HIGH + 기준표 LOW → 병원 권유 대신 "최근 검진 수치는 전단계 기준 아래예요. 다만…" (11/30 팀장님 확정, 12/1 문구)
 * 그 외는 단계 문구 그대로. 모델 LOW + 기준표 CAUTION·HIGH 분기(#157)는 LOW 문구에서
 * "유지해도 좋아요"가 빠지며(12/1) 같은 문장이 돼서 없앰
 */
export function levelMessage(modelLevel: RiskLevel, checkupLevel: RiskLevel | null): string {
  if (modelLevel === 'HIGH' && checkupLevel === 'LOW') return HIGH_MESSAGE_WITH_NORMAL_CHECKUP
  return LEVEL_MESSAGE[modelLevel]
}

/** 단계 한 줄 글자색. 모델 HIGH + 기준표 LOW면 병원 권유가 아니라서 빨강 대신 주의 톤 (배지는 그대로 '높음') */
export function levelMessageTone(modelLevel: RiskLevel, checkupLevel: RiskLevel | null): RiskLevel {
  return modelLevel === 'HIGH' && checkupLevel === 'LOW' ? 'CAUTION' : modelLevel
}

/** S-07 링크 주소 (#153: 접힌 칸이면 펼치고 그 칸으로 이동) */
export function checkupLink(focus: CheckupKey): string {
  return `/checkup?focus=${focus}`
}

/**
 * 단계 기준 (api.md 5-0, 서버 model.py 상수와 같음): 30 미만 LOW / 30–59 CAUTION / 60 이상 HIGH.
 * 게이지의 색 구간과 낮음·주의·높음 글자 위치를 이 기준에 맞춰서, 62점(HIGH) 원이 "주의" 글자 옆에 찍히지 않게 함 (#111 성은 님)
 */
export const CAUTION_MIN_SCORE = 30
export const HIGH_MIN_SCORE = 60

/** 낮음·주의·높음 글자 위치(%): 각 구간의 가운데 → 15 · 45 · 80 */
export const GAUGE_LABEL_PERCENT = {
  LOW: CAUTION_MIN_SCORE / 2,
  CAUTION: (CAUTION_MIN_SCORE + HIGH_MIN_SCORE) / 2,
  HIGH: (HIGH_MIN_SCORE + 100) / 2,
} as const

/** 게이지 표시 위치 0~100(%). 기준표 행처럼 점수가 없으면 null */
export function gaugePercent(score: number | null): number | null {
  if (score === null || !Number.isFinite(score)) return null
  return Math.min(100, Math.max(0, score))
}

export interface FactorLine {
  feature: string
  direction: Factor['direction']
  text: string
  years: string | null // "+5~9살" · "−1~4살" · "+20살 이상", 없으면 null (숫자 숨김)
  yearsSpoken: string | null // 화면 읽기 프로그램용 "5에서 9살 정도 높여요"
}

/** 요인 → 화면 줄. 모르는 feature는 건너뜀, 최대 3개 (빈 배열이면 화면에서 요인 부분 숨김) */
export function factorLines(factors: Factor[] | null, modelVersion?: string | null): FactorLine[] {
  const lines: FactorLine[] = []
  for (const factor of factors ?? []) {
    const text = factorText(factor, modelVersion)
    if (text) lines.push({ feature: factor.feature, direction: factor.direction, text, years: yearsText(factor.years), yearsSpoken: yearsSpoken(factor.years) })
  }
  return lines.slice(0, 3)
}

/** 요인 줄을 "올린 것 / 낮춘 것" 두 묶음으로 (12/7 특강, ANRISK 결과지처럼). 빈 묶음은 빼고, 묶음 안 순서는 그대로 */
export function factorsByDirection(lines: FactorLine[]): { direction: Factor['direction']; lines: FactorLine[] }[] {
  return (['UP', 'DOWN'] as const)
    .map((direction) => ({ direction, lines: lines.filter((line) => line.direction === direction) }))
    .filter((group) => group.lines.length > 0)
}

/**
 * 5-5 다시 계산이 실패했을 때 화면이 할 일 (api.md 5-5)
 *  - 409 이미 계산됨(다른 탭·두 번 누름) → 5-2 다시 불러오기 (200과 같음)
 *  - 404 설문 없음 → 설문
 *  - 503 또 실패 · 시간 초과 · 연결 끊김 등 → 실패 화면 그대로 + 안내 문구
 *  - 401(세션 만료)은 따로 처리하지 않음: 가드가 보던 화면(from)을 담아 /login으로 보냄 (#134)
 */
export type RetryFailureAction = 'RELOAD' | 'ONBOARDING' | 'STAY_FAILED'

export function retryFailureAction(err: unknown): RetryFailureAction {
  if (!(err instanceof ApiError)) return 'STAY_FAILED'
  if (err.status === 409) return 'RELOAD'
  if (err.status === 404) return 'ONBOARDING'
  return 'STAY_FAILED'
}
