// frontend/src/api/predictions.mock.ts
// 백엔드 없이 S-09를 만들 때 쓰는 가짜 예측 API (predictions.ts와 함수 이름·시그니처가 같음).
// 응답 모양은 api.md 5-2·5-3과 서버 views.py 그대로. 점수·요인·건강 나이는 화면 확인용 가짜 값.
// 요인 예시는 #121에서 진짜 v1 모델로 계산한 45세 남성 당뇨 결과(아버지 가족력 +5 → bmi +3 …)를 따름.
// years: 조회 때 계산한 가감 나이. means_by_sex가 없거나 예전 행이면 null (similar·health_age_null 경우)

import { INDEX_NAME } from '../prediction/labels'
import { ApiError } from './client'
import type {
  CheckupBands,
  Disease,
  Factor,
  HealthAge,
  LatestPrediction,
  LatestPredictionsResponse,
  ModelPredictionDetail,
  PredictionDetail,
  RiskLevel,
  SimulationChanges,
  SimulationResult,
} from './predictions'
import { MOCK_PREDICTION_SCENARIOS, type MockPredictionScenario } from './predictions.mockScenarios'

let delayMs = 250 // 로딩 화면 확인용. 테스트는 0
const wait = () => new Promise<void>((resolve) => setTimeout(resolve, delayMs))
const clone = <T>(v: T): T => JSON.parse(JSON.stringify(v)) as T

const CREATED_AT = '2026-11-19T10:40:00+09:00'
const PREVIOUS_AT = '2026-11-12T09:10:00+09:00'

let scenario: MockPredictionScenario = 'normal'
// failed에서 "다시 계산"이 성공하면 true → 그 뒤 5-2·5-3은 normal 결과. 다른 경우로 바꾸면 처음 상태로
let recovered = false

/** 응답 지연(ms). 테스트에서 0으로 */
export function setMockPredictionDelay(ms: number) {
  delayMs = ms
}

/** 가짜 응답 경우 바꾸기 (predictionsApi.setMockScenario로 부름). 모르는 이름은 'normal' */
export function setMockPredictionScenario(next: string | null) {
  const known = (MOCK_PREDICTION_SCENARIOS as readonly string[]).includes(next ?? '') ? (next as MockPredictionScenario) : 'normal'
  if (known !== scenario) recovered = false // 화면이 다시 불러올 때마다 같은 이름으로 부르므로, 바뀔 때만 되돌림
  scenario = known
}

const current = (): MockPredictionScenario => (recovered ? 'normal' : scenario)

function modelRow(id: number, disease: Disease, score: number, level: RiskLevel, health_age: HealthAge | null): LatestPrediction {
  return { id, disease, method: 'MODEL', score, level, health_age, created_at: CREATED_AT }
}

function modelDetail(row: LatestPrediction, factors: Factor[], withPrevious = false): ModelPredictionDetail {
  return {
    id: row.id,
    disease: row.disease,
    method: 'MODEL',
    score: row.score ?? 0,
    level: row.level,
    factors,
    model_version: row.disease === 'DIABETES' ? 'diabetes_risk:v3' : 'hypertension_risk:v3',
    changed_inputs: withPrevious ? [{ feature: 'weight_kg', before: 80.0, after: 78.2 }] : null,
    previous: withPrevious
      ? { id: row.id - 20, score: (row.score ?? 0) + 3, level: row.level, created_at: PREVIOUS_AT, comparable_score: (row.score ?? 0) + 3, change: 'DOWN' }
      : null,
    health_age: row.health_age,
    created_at: CREATED_AT,
  }
}

const AGE = (decade: number | null, out_of_range: HealthAge['out_of_range'] = null, actual_age = 45): HealthAge => ({
  decade,
  actual_age,
  out_of_range,
})

/** 기준표 행(5-2 한 줄 + 5-3 상세) 한 쌍. used_values·checked_on은 5-3에만 */
function criteriaPair(id: number, disease: Disease, level: RiskLevel, used_values: Record<string, number>, checked_on: string, checkup_record_id = 9) {
  const row: LatestPrediction = { id, disease, method: 'CHECKUP_CRITERIA', score: null, level, checkup_record_id, health_age: null, created_at: CREATED_AT }
  const detail: PredictionDetail = {
    id, disease, method: 'CHECKUP_CRITERIA', score: null, level, factors: null, model_version: null,
    changed_inputs: null, previous: null, health_age: null, used_values, checked_on, created_at: CREATED_AT,
  }
  return { row, detail }
}

/** 5-2 checkup_bands (값 → 구간은 서버 checkup_bands.py 기준으로 손으로 맞춤) */
const BANDS = (checked_on: string, rest: Partial<Omit<CheckupBands, 'checked_on' | 'bands_version'>>): CheckupBands => ({
  checked_on,
  bands_version: '2026-12-01',
  blood_pressure: null,
  fasting_glucose: null,
  hba1c: null,
  ...rest,
})

interface MockData {
  latest: LatestPredictionsResponse | 'NO_SURVEY'
  details: PredictionDetail[]
}

function build(name: MockPredictionScenario): MockData {
  const empty = (overrides: Partial<LatestPredictionsResponse> = {}): LatestPredictionsResponse => ({
    health_profile_id: 31,
    predictions: [],
    managed_diseases: [],
    skipped_reason: null,
    metabolic_syndrome: null,
    checkup_bands: null,
    ...overrides,
  })

  switch (name) {
    case 'normal': {
      const dm = modelRow(51, 'DIABETES', 18, 'LOW', AGE(null, 'BELOW'))
      const htn = modelRow(52, 'HYPERTENSION', 45, 'CAUTION', AGE(50))
      return {
        latest: empty({ predictions: [dm, htn] }),
        details: [
          modelDetail(dm, [
            { feature: 'father_diabetes_history', direction: 'UP', years: 5 },
            { feature: 'bmi', direction: 'UP', years: 3 },
            { feature: 'smoking_current', direction: 'DOWN', years: -2 },
          ], true),
          modelDetail(htn, [
            { feature: 'bmi', direction: 'UP', years: 4 },
            { feature: 'mother_hypertension_history', direction: 'UP', years: 3 },
            { feature: 'alcohol_frequency', direction: 'UP', years: 1 },
          ], true),
        ],
      }
    }
    case 'sixties': {
      const dm = modelRow(55, 'DIABETES', 41, 'CAUTION', AGE(60, null, 63))
      const htn = modelRow(56, 'HYPERTENSION', 66, 'HIGH', AGE(60, null, 63))
      return {
        latest: empty({ predictions: [dm, htn] }),
        details: [
          modelDetail(dm, [{ feature: 'bmi', direction: 'UP', years: 3 }]),
          modelDetail(htn, [{ feature: 'bmi', direction: 'UP', years: 4 }, { feature: 'alcohol_frequency', direction: 'UP', years: 2 }]),
        ],
      }
    }
    case 'similar': {
      const dm = modelRow(61, 'DIABETES', 72, 'HIGH', AGE(null, 'ABOVE', 58))
      const htn = modelRow(62, 'HYPERTENSION', 22, 'LOW', AGE(40, null, 43))
      return {
        latest: empty({ predictions: [dm, htn] }),
        details: [
          // age는 #107 전에 저장된 행처럼 섞어 둠 → 화면은 건너뛰어야 함
          modelDetail(dm, [{ feature: 'age', direction: 'UP', years: null }, { feature: 'bmi', direction: 'UP', years: null }]),
          modelDetail(htn, []),
        ],
      }
    }
    case 'health_age_null': {
      const dm = modelRow(71, 'DIABETES', 34, 'CAUTION', null)
      const htn = modelRow(72, 'HYPERTENSION', 21, 'LOW', null)
      return {
        latest: empty({ predictions: [dm, htn] }),
        details: [
          modelDetail(dm, [
            { feature: 'bmi', direction: 'UP', years: null },
            { feature: 'alcohol_amount', direction: 'DOWN', years: null },
          ]),
          modelDetail(htn, [{ feature: 'sibling_hypertension_history', direction: 'DOWN', years: null }]),
        ],
      }
    }
    case 'managed_one': {
      const htn = modelRow(82, 'HYPERTENSION', 31, 'CAUTION', AGE(40))
      return {
        latest: empty({ predictions: [htn], managed_diseases: ['DIABETES'] }),
        details: [modelDetail(htn, [{ feature: 'bmi', direction: 'UP', years: 2 }, { feature: 'alcohol_amount', direction: 'UP', years: 1 }])],
      }
    }
    case 'managed_both':
      return { latest: empty({ managed_diseases: ['DIABETES', 'HYPERTENSION'] }), details: [] }
    case 'pregnant':
      return { latest: empty({ skipped_reason: 'PREGNANT' }), details: [] }
    case 'age_out':
      return { latest: empty({ skipped_reason: 'AGE_OUT_OF_RANGE' }), details: [] }
    case 'failed':
    case 'failed_again':
      return { latest: empty(), details: [] }
    case 'partial_failed': {
      const htn = modelRow(92, 'HYPERTENSION', 45, 'CAUTION', AGE(50))
      return {
        latest: empty({ predictions: [htn] }),
        details: [modelDetail(htn, [{ feature: 'bmi', direction: 'UP', years: 3 }])],
      }
    }
    case 'checkup': {
      const dm = modelRow(101, 'DIABETES', 18, 'LOW', AGE(40))
      const htn = modelRow(102, 'HYPERTENSION', 45, 'CAUTION', AGE(50))
      const htnCheckup: LatestPrediction = {
        id: 103,
        disease: 'HYPERTENSION',
        method: 'CHECKUP_CRITERIA',
        score: null,
        level: 'CAUTION',
        checkup_record_id: 8,
        health_age: null,
        created_at: CREATED_AT,
      }
      return {
        latest: empty({
          predictions: [dm, htn, htnCheckup],
          metabolic_syndrome: { status: 'UNKNOWN', met_count: 2, missing: ['triglyceride', 'hdl_cholesterol'] },
          // 134/86 → 전단계, 공복혈당 92만 → 정상 (당화혈색소 없음 → 당뇨 기준표 행 없음 = ①)
          checkup_bands: BANDS('2026-05-10', {
            blood_pressure: { band: 'PRE', systolic_bp: 'PRE', diastolic_bp: 'PRE' },
            fasting_glucose: 'NORMAL',
          }),
        }),
        details: [
          modelDetail(dm, [{ feature: 'bmi', direction: 'UP', years: 2 }]),
          modelDetail(htn, [{ feature: 'father_hypertension_history', direction: 'UP', years: 4 }, { feature: 'bmi', direction: 'UP', years: 2 }]),
          {
            id: 103,
            disease: 'HYPERTENSION',
            method: 'CHECKUP_CRITERIA',
            score: null,
            level: 'CAUTION',
            factors: null,
            model_version: null,
            changed_inputs: null,
            previous: null,
            health_age: null,
            used_values: { systolic_bp: 134, diastolic_bp: 86 },
            checked_on: '2026-05-10',
            created_at: CREATED_AT,
          },
        ],
      }
    }
    case 'checkup_met': {
      const dm = modelRow(111, 'DIABETES', 34, 'CAUTION', AGE(50))
      const htn = modelRow(112, 'HYPERTENSION', 62, 'HIGH', AGE(60))
      const criteria = (id: number, disease: Disease, level: RiskLevel, used_values: Record<string, number>) => ({
        row: { id, disease, method: 'CHECKUP_CRITERIA', score: null, level, checkup_record_id: 9, health_age: null, created_at: CREATED_AT } as LatestPrediction,
        detail: {
          id, disease, method: 'CHECKUP_CRITERIA', score: null, level, factors: null, model_version: null,
          changed_inputs: null, previous: null, health_age: null, used_values, checked_on: '2026-09-02', created_at: CREATED_AT,
        } as PredictionDetail,
      })
      const dmCheckup = criteria(113, 'DIABETES', 'CAUTION', { fasting_glucose: 112 })
      const htnCheckup = criteria(114, 'HYPERTENSION', 'HIGH', { systolic_bp: 146, diastolic_bp: 92 })
      return {
        latest: empty({
          predictions: [dm, dmCheckup.row, htn, htnCheckup.row],
          metabolic_syndrome: { status: 'MET', met_count: 3, missing: ['hdl_cholesterol'] },
          checkup_bands: BANDS('2026-09-02', {
            blood_pressure: { band: 'HIGH', systolic_bp: 'HIGH', diastolic_bp: 'HIGH' }, // 146/92
            fasting_glucose: 'PRE', // 112
          }),
        }),
        details: [
          modelDetail(dm, [{ feature: 'bmi', direction: 'UP', years: 3 }]),
          dmCheckup.detail,
          modelDetail(htn, [{ feature: 'bmi', direction: 'UP', years: 4 }, { feature: 'alcohol_amount', direction: 'UP', years: 2 }]),
          htnCheckup.detail,
        ],
      }
    }
    case 'checkup_normal_high': {
      // 11/30 배포 서버 확인 계정과 같은 모양: 30세 남, 습관·체중·가족력은 극단인데 검진은 정상 (115/75, 공복 90·당화혈색소 5.3)
      const dm = modelRow(121, 'DIABETES', 66, 'HIGH', AGE(60, null, 30))
      const htn = modelRow(122, 'HYPERTENSION', 74, 'HIGH', AGE(null, 'ABOVE', 30))
      const criteria = (id: number, disease: Disease, used_values: Record<string, number>) => ({
        row: { id, disease, method: 'CHECKUP_CRITERIA', score: null, level: 'LOW', checkup_record_id: 10, health_age: null, created_at: CREATED_AT } as LatestPrediction,
        detail: {
          id, disease, method: 'CHECKUP_CRITERIA', score: null, level: 'LOW', factors: null, model_version: null,
          changed_inputs: null, previous: null, health_age: null, used_values, checked_on: '2026-11-30', created_at: CREATED_AT,
        } as PredictionDetail,
      })
      const dmCheckup = criteria(123, 'DIABETES', { fasting_glucose: 90, hba1c: 5.3 })
      const htnCheckup = criteria(124, 'HYPERTENSION', { systolic_bp: 115, diastolic_bp: 75 })
      return {
        latest: empty({
          predictions: [dm, dmCheckup.row, htn, htnCheckup.row],
          metabolic_syndrome: { status: 'UNKNOWN', met_count: 1, missing: ['triglyceride', 'hdl_cholesterol'] },
          checkup_bands: BANDS('2026-11-30', {
            blood_pressure: { band: 'NORMAL', systolic_bp: 'NORMAL', diastolic_bp: 'NORMAL' }, // 115/75
            fasting_glucose: 'NORMAL', // 90
            hba1c: 'NORMAL', // 5.3
          }),
        }),
        details: [
          modelDetail(dm, [{ feature: 'bmi', direction: 'UP', years: 20 }, { feature: 'alcohol_amount', direction: 'UP', years: 4 }]),
          dmCheckup.detail,
          modelDetail(htn, [{ feature: 'bmi', direction: 'UP', years: 30 }, { feature: 'father_hypertension_history', direction: 'UP', years: 6 }]),
          htnCheckup.detail,
        ],
      }
    }
    case 'managed_checkup': {
      // 둘 다 진단 "예" + 검진 150/95·공복 118·당화혈색소 6.1 → 관리 중 카드에 검진 줄만 (#203), 대사증후군 해당
      const htnCheckup = criteriaPair(131, 'HYPERTENSION', 'HIGH', { systolic_bp: 150, diastolic_bp: 95 }, '2026-11-20')
      const dmCheckup = criteriaPair(132, 'DIABETES', 'CAUTION', { fasting_glucose: 118, hba1c: 6.1 }, '2026-11-20')
      return {
        latest: empty({
          predictions: [dmCheckup.row, htnCheckup.row],
          managed_diseases: ['DIABETES', 'HYPERTENSION'],
          metabolic_syndrome: { status: 'MET', met_count: 3, missing: ['hdl_cholesterol'] },
          checkup_bands: BANDS('2026-11-20', {
            blood_pressure: { band: 'HIGH', systolic_bp: 'HIGH', diastolic_bp: 'HIGH' },
            fasting_glucose: 'PRE',
            hba1c: 'PRE',
          }),
        }),
        details: [dmCheckup.detail, htnCheckup.detail],
      }
    }
    case 'age_out_checkup': {
      // 만 72세 + 검진 125/82·공복 88·당화혈색소 5.4 → 일반 안내 위에 검진 카드(혈압 전단계 + 병원 권유) · 대사증후군 해당 아님
      const htnCheckup = criteriaPair(141, 'HYPERTENSION', 'CAUTION', { systolic_bp: 125, diastolic_bp: 82 }, '2026-10-15')
      const dmCheckup = criteriaPair(142, 'DIABETES', 'LOW', { fasting_glucose: 88, hba1c: 5.4 }, '2026-10-15')
      return {
        latest: empty({
          predictions: [dmCheckup.row, htnCheckup.row],
          skipped_reason: 'AGE_OUT_OF_RANGE',
          metabolic_syndrome: { status: 'NOT_MET', met_count: 1, missing: [] },
          checkup_bands: BANDS('2026-10-15', {
            blood_pressure: { band: 'PRE', systolic_bp: 'ELEVATED', diastolic_bp: 'PRE' },
            fasting_glucose: 'NORMAL',
            hba1c: 'NORMAL',
          }),
        }),
        details: [dmCheckup.detail, htnCheckup.detail],
      }
    }
    case 'checkup_severe': {
      // 185/95 → 매우 높음: 모델 주의여도 "가능한 빨리 진료" 줄, 병원 권유는 생략 / 당뇨는 혈당 없음 → 공복혈당 링크
      const dm = modelRow(151, 'DIABETES', 22, 'LOW', AGE(40))
      const htn = modelRow(152, 'HYPERTENSION', 48, 'CAUTION', AGE(50))
      const htnCheckup = criteriaPair(153, 'HYPERTENSION', 'HIGH', { systolic_bp: 185, diastolic_bp: 95 }, '2026-11-28')
      return {
        latest: empty({
          predictions: [dm, htn, htnCheckup.row],
          metabolic_syndrome: { status: 'UNKNOWN', met_count: 1, missing: ['waist', 'triglyceride', 'hdl_cholesterol', 'fasting_glucose'] },
          checkup_bands: BANDS('2026-11-28', { blood_pressure: { band: 'SEVERE', systolic_bp: 'SEVERE', diastolic_bp: 'HIGH' } }),
        }),
        details: [
          modelDetail(dm, [{ feature: 'bmi', direction: 'UP', years: 2 }]),
          modelDetail(htn, [{ feature: 'bmi', direction: 'UP', years: 4 }]),
          htnCheckup.detail,
        ],
      }
    }
    case 'checkup_one_side': {
      // ① bands만: 수축기 125만 · 공복혈당 92만 → 기준표 행 없이 검진 줄 + "더 입력" 링크(이완기·당화혈색소)
      const dm = modelRow(161, 'DIABETES', 35, 'CAUTION', AGE(50))
      const htn = modelRow(162, 'HYPERTENSION', 28, 'LOW', AGE(40))
      return {
        latest: empty({
          predictions: [dm, htn],
          metabolic_syndrome: { status: 'UNKNOWN', met_count: 0, missing: ['waist', 'triglyceride', 'hdl_cholesterol'] },
          checkup_bands: BANDS('2026-11-25', {
            blood_pressure: { band: 'ELEVATED', systolic_bp: 'ELEVATED', diastolic_bp: null },
            fasting_glucose: 'NORMAL',
          }),
        }),
        details: [modelDetail(dm, [{ feature: 'bmi', direction: 'UP', years: 3 }]), modelDetail(htn, [])],
      }
    }
    case 'checkup_stale': {
      // ② 기준표 행만: 설문 땐 1년 안, 오늘은 1년 넘은 검진 → bands·대사증후군 null, 기준표 행은 안 씀 (모델 높음 문구 그대로)
      const dm = modelRow(171, 'DIABETES', 20, 'LOW', AGE(40))
      const htn = modelRow(172, 'HYPERTENSION', 66, 'HIGH', AGE(60))
      const htnCheckup = criteriaPair(173, 'HYPERTENSION', 'LOW', { systolic_bp: 112, diastolic_bp: 72 }, '2025-11-20')
      return {
        latest: empty({ predictions: [dm, htn, htnCheckup.row] }),
        details: [modelDetail(dm, []), modelDetail(htn, [{ feature: 'smoking_current', direction: 'UP', years: 5 }]), htnCheckup.detail],
      }
    }
    case 'compare_mixed': {
      // 지난번(이전 설문)과 비교: 고혈압 52 → 41 낮아짐, 당뇨 30 → 34 높아짐 (둘 다 문구와 달라진 응답)
      const dm = modelRow(91, 'DIABETES', 34, 'CAUTION', AGE(50))
      const htn = modelRow(92, 'HYPERTENSION', 41, 'CAUTION', AGE(50))
      const previous = (row: LatestPrediction, score: number) => ({
        id: row.id - 20,
        score,
        level: 'CAUTION' as const,
        created_at: PREVIOUS_AT,
        comparable_score: score,
        change: (row.score ?? 0) > score ? ('UP' as const) : ('DOWN' as const),
      })
      return {
        latest: empty({ predictions: [dm, htn] }),
        details: [
          {
            ...modelDetail(dm, [{ feature: 'bmi', direction: 'UP', years: 3 }]),
            previous: previous(dm, 30),
            changed_inputs: [{ feature: 'alcohol_frequency', before: 3, after: 5 }],
          },
          {
            ...modelDetail(htn, [{ feature: 'bmi', direction: 'UP', years: 3 }]),
            previous: previous(htn, 52),
            changed_inputs: [
              { feature: 'weight_kg', before: 82.0, after: 78.5 },
              { feature: 'alcohol_frequency', before: 5, after: 4 },
            ],
          },
        ],
      }
    }
    case 'no_survey':
      return { latest: 'NO_SURVEY', details: [] }
  }
}

export async function getLatestPredictions(): Promise<LatestPredictionsResponse> {
  await wait()
  const { latest } = build(current())
  if (latest === 'NO_SURVEY') throw new ApiError(404, '아직 설문 기록이 없어요.')
  return clone(latest)
}

export async function getPrediction(id: number): Promise<PredictionDetail> {
  await wait()
  const found = build(current()).details.find((d) => d.id === id)
  if (!found) throw new ApiError(404, '예측 기록을 찾을 수 없어요.')
  return clone(found)
}

/** 5-5 다시 계산. failed → 성공(이후 normal), failed_again → 503, 설문 없음 → 404, 이미 결과가 있으면 409 (api.md 5-5) */
export async function retryPredictions(): Promise<void> {
  await wait()
  const { latest } = build(current())
  if (latest === 'NO_SURVEY') throw new ApiError(404, '아직 설문 기록이 없어요.')
  if (current() === 'failed_again') throw new ApiError(503, `${INDEX_NAME}를 계산하지 못했어요. 잠시 후 다시 시도해 주세요.`)
  if (current() !== 'failed') throw new ApiError(409, `이미 계산된 ${INDEX_NAME}가 있어요.`)
  recovered = true
}

/** 5-4 흉내 : 습관마다 정해 둔 만큼만 낮아짐 (화면 확인용 가짜 값) */
export async function simulateHabits(changes: SimulationChanges): Promise<SimulationResult[]> {
  await wait()
  const drop = changes.alcohol_frequency ? 9 : changes.weight_kg ? 6 : 1
  return [
    { disease: 'DIABETES', before: { score: 18, level: 'LOW' }, after: { score: 18 - drop, level: 'LOW' } },
    { disease: 'HYPERTENSION', before: { score: 47, level: 'CAUTION' }, after: { score: 47 - drop, level: 'CAUTION' } },
  ]
}
