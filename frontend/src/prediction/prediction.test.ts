// frontend/src/prediction/prediction.test.ts
// S-09 화면 상태(view)·건강 나이 문구(healthAge)·요인 문구(labels)·가짜 API 모양
// 근거: api.md 5-2·5-3·5-5, #102(건강 나이), #107(요인에서 나이 제외·문구 14개), 11/25 팀장님·현영 님·성은 님 답

import { beforeAll, describe, expect, it } from 'vitest'
import { ApiError } from '../api/client'
import type { CheckupBands, HealthAge, LatestPrediction, LatestPredictionsResponse } from '../api/predictions'
import {
  getLatestPredictions,
  getPrediction,
  retryPredictions,
  setMockPredictionDelay,
  setMockPredictionScenario,
} from '../api/predictions.mock'
import { MOCK_PREDICTION_SCENARIOS } from '../api/predictions.mockScenarios'
import { decadeOf, healthAgeLine, isLowButOlder } from './healthAge'
import {
  bloodPressureText,
  BLOOD_PRESSURE_BAND_TEXT,
  checkupHeading,
  CHECKUP_ADVICE,
  GLUCOSE_BAND_TEXT,
  DISEASE_ORDER,
  HEALTH_AGE_SURVEY_ONLY_NOTE,
  HIGH_MESSAGE_WITH_NORMAL_CHECKUP,
  LEVEL_MESSAGE,
  FAILED_MESSAGE,
  factorText,
  LEVEL_LABEL,
  MANAGED_MESSAGE,
  metabolicMessage,
  yearsSpoken,
  yearsText,
  YEARS_NOTICE,
} from './labels'
import {
  buildPredictionView,
  CAUTION_MIN_SCORE,
  checkupLines,
  checkupLink,
  checkupPrompt,
  levelMessage,
  levelMessageTone,
  metabolicView,
  factorLines,
  factorsByDirection,
  GAUGE_LABEL_PERCENT,
  gaugePercent,
  HIGH_MIN_SCORE,
  retryFailureAction,
  shouldShowAdvice,
  showsSixtiesNotice,
  showsSourceNotice,
  showsSurveyOnlyNote,
} from './view'

const row = (overrides: Partial<LatestPrediction>): LatestPrediction => ({
  id: 1,
  disease: 'DIABETES',
  method: 'MODEL',
  score: 34,
  level: 'CAUTION',
  health_age: null,
  created_at: '2026-11-19T10:40:00+09:00',
  ...overrides,
})

const latest = (overrides: Partial<LatestPredictionsResponse>): LatestPredictionsResponse => ({
  health_profile_id: 31,
  predictions: [],
  managed_diseases: [],
  skipped_reason: null,
  metabolic_syndrome: null,
  ...overrides,
})

const bands = (overrides: Partial<CheckupBands> = {}): CheckupBands => ({
  checked_on: '2026-05-10',
  bands_version: '2026-12-01',
  blood_pressure: null,
  fasting_glucose: null,
  hba1c: null,
  ...overrides,
})

const age = (decade: number | null, out_of_range: HealthAge['out_of_range'], actual_age: number): HealthAge => ({
  decade,
  actual_age,
  out_of_range,
})

describe('buildPredictionView (5-2 → 화면 상태)', () => {
  it('임신·나이 범위 밖은 일반 안내 (M04-b)', () => {
    const none = { isDiagnosed: false, checkup: null, metabolic: null }
    expect(buildPredictionView(latest({ skipped_reason: 'PREGNANT' }))).toEqual({ kind: 'GENERAL', reason: 'PREGNANT', ...none })
    expect(buildPredictionView(latest({ skipped_reason: 'AGE_OUT_OF_RANGE' }))).toEqual({
      kind: 'GENERAL',
      reason: 'AGE_OUT_OF_RANGE',
      ...none,
    })
  })

  it('predictions·managed_diseases 둘 다 비어 있고 이유 없음 → 예측 실패', () => {
    expect(buildPredictionView(latest({}))).toEqual({ kind: 'FAILED' })
  })

  it('카드 순서는 고혈압 → 당뇨 (서버는 당뇨 → 고혈압으로 줌)', () => {
    const view = buildPredictionView(
      latest({ predictions: [row({ id: 51, disease: 'DIABETES' }), row({ id: 52, disease: 'HYPERTENSION' })] }),
    )
    expect(view.kind === 'RESULT' && view.cards.map((c) => c.disease)).toEqual(['HYPERTENSION', 'DIABETES'])
  })

  it('모델 행과 기준표 행을 질환별로 묶음', () => {
    const view = buildPredictionView(
      latest({
        checkup_bands: bands({ blood_pressure: { band: 'PRE', systolic_bp: 'PRE', diastolic_bp: 'PRE' } }),
        predictions: [
          row({ id: 52, disease: 'HYPERTENSION' }),
          row({ id: 53, disease: 'HYPERTENSION', method: 'CHECKUP_CRITERIA', score: null, checkup_record_id: 8 }),
          row({ id: 51, disease: 'DIABETES' }),
        ],
      }),
    )
    if (view.kind !== 'RESULT') throw new Error('RESULT여야 함')
    const [htn, dm] = view.cards
    expect(htn.kind === 'RESULT' && [htn.model.id, htn.checkup?.id]).toEqual([52, 53])
    expect(dm.kind === 'RESULT' && dm.checkup).toBeNull()
  })

  it('진단 "예"인 질환은 관리 중 카드, 둘 다 관리 중이어도 실패가 아님', () => {
    const one = buildPredictionView(latest({ predictions: [row({ disease: 'HYPERTENSION' })], managed_diseases: ['DIABETES'] }))
    expect(one.kind === 'RESULT' && one.cards.map((c) => c.kind)).toEqual(['RESULT', 'MANAGED'])

    const both = buildPredictionView(latest({ managed_diseases: ['DIABETES', 'HYPERTENSION'] }))
    expect(both.kind === 'RESULT' && both.cards.map((c) => c.kind)).toEqual(['MANAGED', 'MANAGED'])
  })

  it('한 질환만 모델 행이 없으면 그 카드만 MISSING', () => {
    const view = buildPredictionView(latest({ predictions: [row({ disease: 'HYPERTENSION' })] }))
    expect(view.kind === 'RESULT' && view.cards.map((c) => c.kind)).toEqual(['RESULT', 'MISSING'])
  })
})

describe('gaugePercent', () => {
  it('점수 그대로 0~100, 범위 밖은 자름, 점수 없으면 null', () => {
    expect(gaugePercent(34)).toBe(34)
    expect(gaugePercent(0)).toBe(0)
    expect(gaugePercent(100)).toBe(100)
    expect(gaugePercent(130)).toBe(100)
    expect(gaugePercent(null)).toBeNull()
  })
})

describe('게이지 글자 위치 (#111 성은 님)', () => {
  it('단계 기준 30·60 (서버 model.py와 같음), 글자는 구간 가운데 15·45·80%', () => {
    expect([CAUTION_MIN_SCORE, HIGH_MIN_SCORE]).toEqual([30, 60])
    expect(GAUGE_LABEL_PERCENT).toEqual({ LOW: 15, CAUTION: 45, HIGH: 80 })
  })

  it('글자는 자기 단계 구간 안에 있음 (62점 HIGH 원은 60% 구분선 오른쪽 = "높음" 구간)', () => {
    expect(GAUGE_LABEL_PERCENT.LOW).toBeLessThan(CAUTION_MIN_SCORE)
    expect(GAUGE_LABEL_PERCENT.CAUTION).toBeGreaterThanOrEqual(CAUTION_MIN_SCORE)
    expect(GAUGE_LABEL_PERCENT.CAUTION).toBeLessThan(HIGH_MIN_SCORE)
    expect(GAUGE_LABEL_PERCENT.HIGH).toBeGreaterThanOrEqual(HIGH_MIN_SCORE)
    expect(gaugePercent(62)).toBeGreaterThanOrEqual(HIGH_MIN_SCORE)
  })
})

describe('healthAgeLine (건강 나이 한 줄)', () => {
  it('null이면 줄 숨김 (기준표 행·곡선 읽기 실패·예전 모델 행)', () => {
    expect(healthAgeLine(null)).toBeNull()
  })

  it('같은 10살 구간이면 "비슷한 수준" (45세·40대)', () => {
    expect(healthAgeLine(age(40, null, 45))).toEqual({
      level: '40대 수준',
      compare: 'SIMILAR',
      compareText: '실제 나이와 비슷한 수준이에요',
    })
  })

  it('구간이 다를 때만 높게 / 낮게 (45세: 50대 높게, 30대 낮게)', () => {
    expect(healthAgeLine(age(50, null, 45))?.compare).toBe('HIGHER')
    expect(healthAgeLine(age(30, null, 45))?.compare).toBe('LOWER')
  })

  it('구간 경계: 49세·50대는 높게, 50세·50대는 비슷', () => {
    expect(healthAgeLine(age(50, null, 49))?.compare).toBe('HIGHER')
    expect(healthAgeLine(age(50, null, 50))?.compare).toBe('SIMILAR')
  })

  it('곡선 밖: BELOW "30세 미만 수준"은 늘 낮게, ABOVE "69세 초과 수준"은 늘 높게', () => {
    expect(healthAgeLine(age(null, 'BELOW', 30))).toMatchObject({ level: '30세 미만 수준', compare: 'LOWER' })
    expect(healthAgeLine(age(null, 'ABOVE', 69))).toMatchObject({ level: '69세 초과 수준', compare: 'HIGHER' })
  })

  it('decade·out_of_range 둘 다 없으면 숨김', () => {
    expect(healthAgeLine(age(null, null, 45))).toBeNull()
  })

  it('decadeOf: 만 나이 → 10살 구간', () => {
    expect([decadeOf(30), decadeOf(39), decadeOf(45), decadeOf(69)]).toEqual([30, 30, 40, 60])
  })
})

describe('isLowButOlder (낮음인데 건강 나이는 높게, 12/22)', () => {
  const higher = healthAgeLine({ decade: 50, out_of_range: null, actual_age: 45 })
  const similar = healthAgeLine({ decade: 40, out_of_range: null, actual_age: 45 })

  it('지수가 낮음이고 건강 나이가 실제보다 높을 때만', () => {
    expect(isLowButOlder('LOW', higher)).toBe(true)
    expect(isLowButOlder('CAUTION', higher)).toBe(false)
    expect(isLowButOlder('LOW', similar)).toBe(false)
    expect(isLowButOlder('LOW', null)).toBe(false)
  })
})

describe('요인 문구 (#107)', () => {
  it('7개 feature × UP/DOWN = 14개 모두 문구가 있음', () => {
    const features = [
      'bmi',
      'father_diabetes_history',
      'mother_hypertension_history',
      'sibling_diabetes_history',
      'alcohol_frequency',
      'alcohol_amount',
      'smoking_current',
    ]
    for (const feature of features) {
      for (const direction of ['UP', 'DOWN'] as const) {
        expect(factorText({ feature, direction }), `${feature} ${direction}`).toBeTruthy()
      }
    }
  })

  it('가족력은 질환 상관없이 "누구의 가족력"', () => {
    expect(factorText({ feature: 'father_diabetes_history', direction: 'UP' })).toBe('아버지 가족력이 있어요')
    expect(factorText({ feature: 'father_hypertension_history', direction: 'UP' })).toBe('아버지 가족력이 있어요')
    expect(factorText({ feature: 'sibling_hypertension_history', direction: 'DOWN' })).toBe('형제자매 가족력이 없어요')
  })

  it('술 DOWN은 안 마시는 분에게도 맞는 문장 (양은 "한 번에" 없음)', () => {
    expect(factorText({ feature: 'alcohol_amount', direction: 'DOWN', years: -1 })).toBe('술 마시는 양이 같은 성별 평균보다 적어요')
    expect(factorText({ feature: 'alcohol_amount', direction: 'UP', years: 1 })).toBe('한 번에 마시는 양이 같은 성별 평균보다 많아요')
    expect(factorText({ feature: 'alcohol_frequency', direction: 'DOWN', years: -1 })).toBe('술 마시는 횟수가 같은 성별 평균보다 적어요')
  })

  it('age·sex·모르는 값은 null → 건너뜀 (#107 전에 저장된 행)', () => {
    expect(factorText({ feature: 'age', direction: 'UP' })).toBeNull()
    expect(factorText({ feature: 'sex', direction: 'DOWN' })).toBeNull()
    expect(factorText({ feature: 'mystery', direction: 'UP' })).toBeNull()
  })

  it('factorLines: 모르는 값은 빼고 순서 유지, 최대 3개, null·빈 배열은 []', () => {
    const lines = factorLines([
      { feature: 'age', direction: 'UP' },
      { feature: 'bmi', direction: 'UP' },
      { feature: 'smoking_current', direction: 'DOWN' },
    ])
    expect(lines.map((l) => l.text)).toEqual(['체중(BMI)이 평균보다 높아요', '지금 담배(궐련형 전자담배 포함)를 피우지 않아요']) // years 없음 = 옛 기준
    expect(factorLines(null)).toEqual([])
    expect(factorLines([])).toEqual([])
  })
})

describe('가감 나이 years (#114·#121)', () => {
  it('yearsText: 구간 1~4 / 5~9 / 10~19 / 20 이상, 음수는 "−"(U+2212), 0·null·없음은 숨김 (11/27 범위 표시)', () => {
    expect(yearsText(5)).toBe('+5~9살')
    expect(yearsText(-1)).toBe('\u22121~4살')
    expect(yearsText(0)).toBeNull()
    expect(yearsText(null)).toBeNull()
    expect(yearsText(undefined)).toBeNull()
  })

  it('구간 경계 (서버 반올림 경계 4.5·9.5·19.5와 같음)', () => {
    expect([1, 4, 5, 9, 10, 19, 20, 60].map(yearsText)).toEqual([
      '+1~4살',
      '+1~4살',
      '+5~9살',
      '+5~9살',
      '+10~19살',
      '+10~19살',
      '+20살 이상',
      '+20살 이상',
    ])
    expect([-4, -5, -19, -20].map(yearsText)).toEqual(['\u22121~4살', '\u22125~9살', '\u221210~19살', '\u221220살 이상'])
  })

  it('정수가 아니어도 반올림해서 같은 구간 (서버는 정수, 방어용)', () => {
    expect(yearsText(4.4)).toBe('+1~4살')
    expect(yearsText(4.5)).toBe('+5~9살')
    expect(yearsText(0.4)).toBeNull()
  })

  it('화면 읽기용 문장은 "~"·"−" 없이 말로', () => {
    expect(yearsSpoken(7)).toBe('5에서 9살 정도 높여요')
    expect(yearsSpoken(-2)).toBe('1에서 4살 정도 낮춰요')
    expect(yearsSpoken(25)).toBe('20살 이상 높여요')
    expect(yearsSpoken(0)).toBeNull()
  })

  it('ℹ️ 안내에 "정도"가 들어감 (범위 표시와 맞춤)', () => {
    expect(YEARS_NOTICE).toContain('몇 살 정도')
  })

  it('체중·음주 4개는 "같은 성별 평균", 가족력·흡연은 그대로 (#114 성은 님)', () => {
    expect(factorText({ feature: 'bmi', direction: 'DOWN', years: -2 })).toBe('체중(BMI)이 같은 성별 평균보다 낮아요')
    expect(factorText({ feature: 'alcohol_frequency', direction: 'UP', years: 1 })).toBe('술 마시는 횟수가 같은 성별 평균보다 많아요')
    expect(factorText({ feature: 'father_diabetes_history', direction: 'UP' })).toBe('아버지 가족력이 있어요')
    expect(factorText({ feature: 'smoking_current', direction: 'DOWN' })).toBe('지금 담배(궐련형 전자담배 포함)를 피우지 않아요')
  })

  it('years가 null·없음이면 옛 기준(남녀 합친 평균)이라 체중·음주는 "같은 성별" 없이 (#123 현영 님)', () => {
    expect(factorText({ feature: 'bmi', direction: 'UP', years: null })).toBe('체중(BMI)이 평균보다 높아요')
    expect(factorText({ feature: 'alcohol_frequency', direction: 'DOWN' })).toBe('술 마시는 횟수가 평균보다 적어요')
    expect(factorText({ feature: 'alcohol_amount', direction: 'DOWN', years: null })).toBe('술 마시는 양이 평균보다 적어요')
    expect(factorText({ feature: 'mother_diabetes_history', direction: 'UP', years: null })).toBe('어머니 가족력이 있어요')
    expect(factorText({ feature: 'smoking_current', direction: 'UP', years: null })).toBe('지금 담배(궐련형 전자담배 포함)를 피워요')
  })

  it('흡연은 그 행 모델 버전 기준: v1, v2는 일반담배만, v3부터 궐련형 포함 (#474 리뷰)', () => {
    expect(factorText({ feature: 'smoking_current', direction: 'DOWN', years: -1 }, 'diabetes_risk:v2')).toBe('지금 일반담배를 피우지 않아요')
    expect(factorText({ feature: 'smoking_current', direction: 'UP', years: 1 }, 'hypertension_risk:v1')).toBe('지금 일반담배를 피워요')
    expect(factorText({ feature: 'smoking_current', direction: 'DOWN', years: -1 }, 'diabetes_risk:v3')).toBe('지금 담배(궐련형 전자담배 포함)를 피우지 않아요')
    expect(factorText({ feature: 'smoking_current', direction: 'UP', years: 1 }, null)).toBe('지금 담배(궐련형 전자담배 포함)를 피워요')
    const lines = factorLines([{ feature: 'smoking_current', direction: 'UP', years: 2 }], 'diabetes_risk:v2')
    expect(lines.map((l) => l.text)).toEqual(['지금 일반담배를 피워요'])
  })

  it('factorLines가 years를 붙이고, null·키 없음(예전 응답)이면 숫자 없이', () => {
    const lines = factorLines([
      { feature: 'father_diabetes_history', direction: 'UP', years: 5 },
      { feature: 'smoking_current', direction: 'DOWN', years: -2 },
      { feature: 'bmi', direction: 'UP', years: null },
      { feature: 'alcohol_frequency', direction: 'UP' },
    ])
    expect(lines.map((l) => l.years)).toEqual(['+5~9살', '\u22121~4살', null])
    expect(lines.map((l) => l.yearsSpoken)).toEqual(['5에서 9살 정도 높여요', '1에서 4살 정도 낮춰요', null])
  })
})

describe('문구 상수', () => {
  it('단계 글자 3개 (색만으로 구분 X)', () => {
    expect(LEVEL_LABEL).toEqual({ LOW: '낮음', CAUTION: '주의', HIGH: '높음' })
  })

  it('질환 순서는 고혈압 → 당뇨', () => {
    expect(DISEASE_ORDER).toEqual(['HYPERTENSION', 'DIABETES'])
  })
})

describe('가짜 API (predictions.mock)', () => {
  beforeAll(() => setMockPredictionDelay(0))

  it.each(MOCK_PREDICTION_SCENARIOS.filter((s) => s !== 'no_survey'))(
    '%s: 5-2의 모든 행을 5-3으로 열 수 있고, 같은 id·질환·단계·건강 나이',
    async (scenario) => {
      setMockPredictionScenario(scenario)
      const res = await getLatestPredictions()
      for (const p of res.predictions) {
        const detail = await getPrediction(p.id)
        expect(detail).toMatchObject({ id: p.id, disease: p.disease, method: p.method, level: p.level })
        expect(detail.health_age).toEqual(p.health_age)
        if (p.method === 'CHECKUP_CRITERIA') expect(p.health_age).toBeNull()
      }
    },
  )

  it('no_survey: 5-2가 404', async () => {
    setMockPredictionScenario('no_survey')
    await expect(getLatestPredictions()).rejects.toMatchObject({ status: 404 })
  })

  it('없는 id는 404', async () => {
    setMockPredictionScenario('normal')
    await expect(getPrediction(999)).rejects.toMatchObject({ status: 404 })
  })
})

describe('다시 계산 (5-5)', () => {
  beforeAll(() => setMockPredictionDelay(0))

  it.each([
    [409, 'RELOAD'],
    [404, 'ONBOARDING'],
    [401, 'STAY_FAILED'], // 세션 만료는 가드가 /login으로 (#134)
    [503, 'STAY_FAILED'],
    [0, 'STAY_FAILED'], // 시간 초과(#130)
    [500, 'STAY_FAILED'],
  ] as const)('%i → %s', (status, action) => {
    expect(retryFailureAction(new ApiError(status, '문구'))).toBe(action)
  })

  it('ApiError가 아니면(연결 끊김 등) 실패 화면 그대로', () => {
    expect(retryFailureAction(new TypeError('Failed to fetch'))).toBe('STAY_FAILED')
  })

  it('문구에 "준비 중"이 남아 있지 않음', () => {
    expect(FAILED_MESSAGE).not.toContain('준비 중')
  })

  it('가짜 failed: 다시 계산 성공 → 5-2가 결과로 바뀌고, 다시 부르면 409', async () => {
    setMockPredictionScenario('failed')
    setMockPredictionScenario('normal')
    setMockPredictionScenario('failed') // 다른 경우를 거쳐 처음 상태로
    expect(buildPredictionView(await getLatestPredictions()).kind).toBe('FAILED')
    await retryPredictions()
    setMockPredictionScenario('failed') // 화면이 다시 불러올 때처럼 같은 이름으로 불러도 유지
    expect(buildPredictionView(await getLatestPredictions()).kind).toBe('RESULT')
    await expect(retryPredictions()).rejects.toMatchObject({ status: 409 })
  })

  it('가짜 failed_again: 503이고 실패 그대로', async () => {
    setMockPredictionScenario('failed_again')
    await expect(retryPredictions()).rejects.toMatchObject({ status: 503 })
    expect(buildPredictionView(await getLatestPredictions()).kind).toBe('FAILED')
  })

  it('가짜 no_survey: 404', async () => {
    setMockPredictionScenario('no_survey')
    await expect(retryPredictions()).rejects.toMatchObject({ status: 404 })
  })
})

describe('검진 기준표 줄 · S-07 링크 (12/4, api.md 5-1)', () => {
  const ms = (status: 'MET' | 'NOT_MET' | 'UNKNOWN', met_count: number, missing: string[]) => ({ status, met_count, missing })

  it('기준표 행이 있으면 링크 없음, 없으면 링크', () => {
    const view = buildPredictionView(
      latest({
        predictions: [
          row({ id: 52, disease: 'HYPERTENSION' }),
          row({ id: 53, disease: 'HYPERTENSION', method: 'CHECKUP_CRITERIA', score: null, checkup_record_id: 8 }),
          row({ id: 51, disease: 'DIABETES' }),
        ],
        metabolic_syndrome: ms('UNKNOWN', 2, ['triglyceride', 'hdl_cholesterol']),
        checkup_bands: bands({ blood_pressure: { band: 'PRE', systolic_bp: 'PRE', diastolic_bp: 'PRE' }, fasting_glucose: 'NORMAL' }),
      }),
    )
    if (view.kind !== 'RESULT') throw new Error('RESULT여야 함')
    const [htn, dm] = view.cards
    expect(htn.kind === 'RESULT' && htn.prompt).toBeNull()
    expect(dm.kind === 'RESULT' && dm.prompt).toEqual({ kind: 'MORE', focus: 'hba1c' })
  })

  it('유효한 검진 없음(checkup_bands null) → NONE, 질환 첫 칸', () => {
    expect(checkupPrompt('HYPERTENSION', null)).toEqual({ kind: 'NONE', focus: 'systolic_bp' })
    expect(checkupPrompt('DIABETES', null)).toEqual({ kind: 'NONE', focus: 'fasting_glucose' })
  })

  it('검진은 있는데 판정 없음 → 그 질환 값이 있으면 MORE(빠진 칸), 하나도 없으면 NONE', () => {
    // 그 질환 값이 하나도 없으면 NONE (#211 지연 님 리뷰)
    expect(checkupPrompt('HYPERTENSION', bands({ fasting_glucose: 'NORMAL' }))).toEqual({ kind: 'NONE', focus: 'systolic_bp' })
    expect(checkupPrompt('DIABETES', bands({ blood_pressure: { band: 'NORMAL', systolic_bp: 'NORMAL', diastolic_bp: 'NORMAL' } }))).toEqual({
      kind: 'NONE',
      focus: 'fasting_glucose',
    })
    const systolicOnly = bands({ blood_pressure: { band: 'NORMAL', systolic_bp: 'NORMAL', diastolic_bp: null } })
    expect(checkupPrompt('HYPERTENSION', systolicOnly)).toEqual({ kind: 'MORE', focus: 'diastolic_bp' })
    const diastolicOnly = bands({ blood_pressure: { band: 'NORMAL', systolic_bp: null, diastolic_bp: 'NORMAL' } })
    expect(checkupPrompt('HYPERTENSION', diastolicOnly)).toEqual({ kind: 'MORE', focus: 'systolic_bp' })
    expect(checkupPrompt('DIABETES', bands({ hba1c: 'NORMAL' }))).toEqual({ kind: 'MORE', focus: 'fasting_glucose' })
    expect(checkupPrompt('DIABETES', bands({ fasting_glucose: 'NORMAL' }))).toEqual({ kind: 'MORE', focus: 'hba1c' })
  })

  it('넣은 값에 PRE 이상이 있거나 다 넣었으면 링크 없음 (#208 e986838: 기준표 행이 아니라 bands로)', () => {
    expect(checkupPrompt('HYPERTENSION', bands({ blood_pressure: { band: 'PRE', systolic_bp: 'PRE', diastolic_bp: null } }))).toBeNull()
    expect(checkupPrompt('DIABETES', bands({ hba1c: 'HIGH' }))).toBeNull()
    expect(checkupPrompt('DIABETES', bands({ fasting_glucose: 'NORMAL', hba1c: 'NORMAL' }))).toBeNull()
    expect(checkupPrompt('HYPERTENSION', bands({ blood_pressure: { band: 'ELEVATED', systolic_bp: 'ELEVATED', diastolic_bp: null } }))).toEqual({
      kind: 'MORE',
      focus: 'diastolic_bp',
    })
    expect(checkupPrompt('DIABETES', bands({ fasting_glucose: 'LOW' }))).toEqual({ kind: 'MORE', focus: 'hba1c' })
  })

  it('링크 주소는 S-07 ?focus= (#153)', () => {
    expect(checkupLink('triglyceride')).toBe('/checkup?focus=triglyceride')
  })

  it('모델 낮음은 검진과 상관없이 "상대적으로 낮은 편이에요"까지만 (12/1 1-⑦, #157 분기는 같은 문장이라 없앰)', () => {
    for (const checkup of ['LOW', 'CAUTION', 'HIGH', null] as const) {
      expect(levelMessage('LOW', checkup)).toBe('상대적으로 낮은 편이에요')
    }
    expect(LEVEL_MESSAGE.LOW).not.toContain('유지')
    expect(levelMessage('CAUTION', 'HIGH')).toBe(LEVEL_MESSAGE.CAUTION)
  })

  it('관리 중 문구는 진료를 전제하지 않음 (12/1 1-⑧)', () => {
    expect(MANAGED_MESSAGE).toBe('이미 진단받은 질환은 관리 지수를 보여 드리지 않아요. 담당 의료진과 꾸준히 관리해 보세요.')
  })

  it('모델 높음 + 기준표 정상이면 병원 권유 대신 검진 정상 문장, 글자색은 주의 톤 (11/30 팀장님)', () => {
    expect(levelMessage('HIGH', 'LOW')).toBe(HIGH_MESSAGE_WITH_NORMAL_CHECKUP)
    expect(levelMessageTone('HIGH', 'LOW')).toBe('CAUTION')
    // 그 외는 그대로: 모델 높음 + 기준표 주의·높음·없음, 모델 주의 + 기준표 정상
    expect(levelMessage('HIGH', 'CAUTION')).toBe(LEVEL_MESSAGE.HIGH)
    expect(levelMessage('HIGH', 'HIGH')).toBe(LEVEL_MESSAGE.HIGH)
    expect(levelMessage('HIGH', null)).toBe(LEVEL_MESSAGE.HIGH)
    expect(levelMessage('CAUTION', 'LOW')).toBe(LEVEL_MESSAGE.CAUTION)
    expect(levelMessageTone('HIGH', null)).toBe('HIGH')
    expect(levelMessageTone('HIGH', 'HIGH')).toBe('HIGH')
    expect(levelMessageTone('LOW', 'HIGH')).toBe('LOW')
  })

  it('검진 정상 문장·건강 나이 설명에 진단·병원 권유가 없고 "최근"·가족력이 들어 있음', () => {
    expect(HIGH_MESSAGE_WITH_NORMAL_CHECKUP).toBe('최근 검진 수치는 전단계 기준 아래예요. 다만 지금 습관이 이어지면 위험이 높아질 수 있어요')
    expect(HIGH_MESSAGE_WITH_NORMAL_CHECKUP).not.toContain('정상')
    expect(HIGH_MESSAGE_WITH_NORMAL_CHECKUP).not.toContain('병원')
    expect(HEALTH_AGE_SURVEY_ONLY_NOTE).toContain('가족력')
    for (const text of [HIGH_MESSAGE_WITH_NORMAL_CHECKUP, HEALTH_AGE_SURVEY_ONLY_NOTE]) expect(text).not.toContain('진단')
  })

  it('병원 권유는 모델 높음 한 줄과 같은 문장 (#157)', () => {
    expect(CHECKUP_ADVICE).toBe(LEVEL_MESSAGE.HIGH)
  })

  it('검진 날짜는 점으로, 날짜가 없으면 날짜 없이', () => {
    expect(checkupHeading('2026-05-10')).toBe('검진 수치(2026.05.10) 기준')
    expect(checkupHeading(null)).toBe('검진 수치 기준')
  })
})

describe('대사증후군 카드 (api.md 5-1)', () => {
  it('null이면 카드 숨김', () => {
    expect(metabolicView(null)).toBeNull()
    expect(buildPredictionView(latest({ predictions: [row({})] }))).toMatchObject({ metabolic: null })
  })

  it('판단 어려움: 빠진 항목 이름 + 첫 빠진 칸 링크. 기준 이름 → 입력칸 이름 (waist → waist_cm, blood_pressure → systolic_bp)', () => {
    expect(metabolicView({ status: 'UNKNOWN', met_count: 2, missing: ['triglyceride', 'hdl_cholesterol'] })).toEqual({
      status: 'UNKNOWN',
      metCount: 2,
      missingLabels: ['중성지방', 'HDL'],
      focus: 'triglyceride',
    })
    expect(metabolicView({ status: 'UNKNOWN', met_count: 1, missing: ['waist', 'blood_pressure'] })?.focus).toBe('waist_cm')
    expect(metabolicView({ status: 'UNKNOWN', met_count: 2, missing: ['blood_pressure'] })?.focus).toBe('systolic_bp')
  })

  it('해당·해당 아님은 빠진 항목이 있어도 링크 없음, 모르는 기준 이름은 뺌', () => {
    expect(metabolicView({ status: 'MET', met_count: 3, missing: ['hdl_cholesterol'] })?.focus).toBeNull()
    expect(metabolicView({ status: 'NOT_MET', met_count: 0, missing: ['waist', 'triglyceride'] })?.focus).toBeNull()
    expect(metabolicView({ status: 'UNKNOWN', met_count: 2, missing: ['ldl'] })).toMatchObject({ missingLabels: [], focus: null })
  })

  it('문구: Figma 예시 그대로, 을/를은 받침으로', () => {
    expect(metabolicMessage('UNKNOWN', 2, ['중성지방', 'HDL'])).toBe('5개 기준 중 2개 해당. 중성지방, HDL을 넣으면 알 수 있어요')
    expect(metabolicMessage('UNKNOWN', 1, ['허리둘레'])).toBe('5개 기준 중 1개 해당. 허리둘레를 넣으면 알 수 있어요')
    expect(metabolicMessage('UNKNOWN', 2, ['공복혈당'])).toBe('5개 기준 중 2개 해당. 공복혈당을 넣으면 알 수 있어요')
    expect(metabolicMessage('NOT_MET', 1, ['waist'])).toBe('5개 기준 중 1개 해당')
    expect(metabolicMessage('MET', 3, [])).toContain('병원')
  })
})

describe('검진 줄 (api.md 5-1 #208, 5-2 checkup_bands #205)', () => {
  const htnModel = (level: 'LOW' | 'CAUTION' | 'HIGH', score = 45) => row({ id: 52, disease: 'HYPERTENSION', level, score })
  const htnCriteria = (level: 'LOW' | 'CAUTION' | 'HIGH') =>
    row({ id: 53, disease: 'HYPERTENSION', method: 'CHECKUP_CRITERIA', score: null, level, checkup_record_id: 8 })
  const dmModel = row({ id: 51, disease: 'DIABETES', level: 'LOW', score: 18 })
  const bp = (band: 'LOW' | 'NORMAL' | 'ELEVATED' | 'PRE' | 'HIGH' | 'SEVERE') => ({ band, systolic_bp: band, diastolic_bp: band })

  it('문구는 #208 표 글자 그대로', () => {
    expect(BLOOD_PRESSURE_BAND_TEXT).toEqual({
      LOW: '혈압은 낮은 편이에요. 어지럼 같은 증상이 있으면 확인해 보세요',
      NORMAL: '혈압은 정상 범위예요',
      ELEVATED: '혈압은 주의혈압 범위예요',
      PRE: '혈압은 고혈압 전단계 범위예요',
      HIGH: '혈압은 고혈압 범위예요',
      SEVERE: '혈압이 매우 높아요. 가능한 빨리 진료를 받아 보세요',
    })
    expect(GLUCOSE_BAND_TEXT.fasting_glucose).toEqual({
      LOW: '공복혈당은 낮은 편이에요. 어지럼이나 식은땀 같은 증상이 있으면 확인해 보세요',
      NORMAL: '공복혈당은 정상 범위예요',
      PRE: '공복혈당은 당뇨 전단계 범위예요',
      HIGH: '공복혈당은 당뇨 범위예요',
    })
    expect(GLUCOSE_BAND_TEXT.hba1c).toEqual({
      LOW: '당화혈색소는 낮게 나왔어요. 다른 수치와 같이 확인해 보세요',
      NORMAL: '당화혈색소는 정상 범위예요',
      PRE: '당화혈색소는 당뇨 전단계 범위예요',
      HIGH: '당화혈색소는 당뇨 범위예요',
    })
    const all = [...Object.values(BLOOD_PRESSURE_BAND_TEXT), ...Object.values(GLUCOSE_BAND_TEXT.fasting_glucose), ...Object.values(GLUCOSE_BAND_TEXT.hba1c)]
    for (const text of all) expect(text).not.toContain('진단')
  })

  it('혈압 한쪽만 넣었으면 넣은 값 이름으로 ("혈압이"도 "수축기 혈압이")', () => {
    expect(bloodPressureText({ band: 'NORMAL', systolic_bp: 'NORMAL', diastolic_bp: null })).toBe('수축기 혈압은 정상 범위예요')
    expect(bloodPressureText({ band: 'PRE', systolic_bp: null, diastolic_bp: 'PRE' })).toBe('이완기 혈압은 고혈압 전단계 범위예요')
    expect(bloodPressureText({ band: 'ELEVATED', systolic_bp: 'ELEVATED', diastolic_bp: null })).toBe('수축기 혈압은 주의혈압 범위예요')
    expect(bloodPressureText({ band: 'SEVERE', systolic_bp: 'SEVERE', diastolic_bp: null })).toBe(
      '수축기 혈압이 매우 높아요. 가능한 빨리 진료를 받아 보세요',
    )
    expect(bloodPressureText({ band: 'LOW', systolic_bp: 'NORMAL', diastolic_bp: 'LOW' })).toBe(BLOOD_PRESSURE_BAND_TEXT.LOW)
  })

  it('혈당은 넣은 값마다 한 줄, 안 잰 값은 말하지 않음', () => {
    expect(checkupLines('DIABETES', bands({ fasting_glucose: 'NORMAL' })).map((l) => l.text)).toEqual(['공복혈당은 정상 범위예요'])
    expect(checkupLines('DIABETES', bands({ fasting_glucose: 'NORMAL', hba1c: 'PRE' })).map((l) => l.text)).toEqual([
      '공복혈당은 정상 범위예요',
      '당화혈색소는 당뇨 전단계 범위예요',
    ])
    expect(checkupLines('DIABETES', bands({ blood_pressure: bp('PRE') }))).toEqual([])
    expect(checkupLines('HYPERTENSION', null)).toEqual([])
  })

  it('글자색: 정상은 낮음 색, 낮음·주의혈압·전단계는 주의 색, 질환 범위·매우 높음은 높음 색', () => {
    const tone = (band: Parameters<typeof bp>[0]) => checkupLines('HYPERTENSION', bands({ blood_pressure: bp(band) }))[0].tone
    expect([tone('NORMAL'), tone('LOW'), tone('ELEVATED'), tone('PRE'), tone('HIGH'), tone('SEVERE')]).toEqual([
      'LOW', 'CAUTION', 'CAUTION', 'CAUTION', 'HIGH', 'HIGH',
    ])
    expect(checkupLines('DIABETES', bands({ fasting_glucose: 'LOW', hba1c: 'HIGH' })).map((l) => l.tone)).toEqual(['CAUTION', 'HIGH'])
  })

  it('병원 권유: 기준표 주의·높음일 때만, 모델 높음이면 생략 (#157)', () => {
    const b = bands({ blood_pressure: bp('PRE') })
    expect(shouldShowAdvice('HYPERTENSION', htnCriteria('CAUTION'), 'CAUTION', b)).toBe(true)
    expect(shouldShowAdvice('HYPERTENSION', htnCriteria('CAUTION'), 'LOW', b)).toBe(true)
    expect(shouldShowAdvice('HYPERTENSION', htnCriteria('CAUTION'), 'HIGH', b)).toBe(false)
    expect(shouldShowAdvice('HYPERTENSION', htnCriteria('LOW'), 'CAUTION', b)).toBe(false)
    expect(shouldShowAdvice('HYPERTENSION', null, 'CAUTION', b)).toBe(false)
  })

  it('매우 높음: 모델 단계와 상관없이 줄이 보이고, 병원 권유는 생략 (#208 리뷰)', () => {
    const view = buildPredictionView(
      latest({
        predictions: [dmModel, htnModel('CAUTION'), htnCriteria('HIGH')],
        checkup_bands: bands({ blood_pressure: { band: 'SEVERE', systolic_bp: 'SEVERE', diastolic_bp: 'HIGH' } }),
      }),
    )
    if (view.kind !== 'RESULT' || view.cards[0].kind !== 'RESULT') throw new Error('고혈압 결과 카드여야 함')
    expect(view.cards[0].lines.map((l) => l.text)).toEqual([BLOOD_PRESSURE_BAND_TEXT.SEVERE])
    expect(view.cards[0].showAdvice).toBe(false)
    expect(levelMessage(view.cards[0].model.level, view.cards[0].checkup?.level ?? null)).toBe(LEVEL_MESSAGE.CAUTION)
  })

  it('① bands만(넣은 값 정상, 항목 빠짐): 기준표 행 없이 검진 줄 + 더 넣기 링크, 병원 권유 없음', () => {
    const view = buildPredictionView(
      latest({
        predictions: [dmModel, htnModel('LOW', 28)],
        metabolic_syndrome: { status: 'UNKNOWN', met_count: 0, missing: ['waist'] },
        checkup_bands: bands({ blood_pressure: { band: 'ELEVATED', systolic_bp: 'ELEVATED', diastolic_bp: null }, fasting_glucose: 'NORMAL' }),
      }),
    )
    if (view.kind !== 'RESULT') throw new Error('RESULT여야 함')
    const [htn, dm] = view.cards
    if (htn.kind !== 'RESULT' || dm.kind !== 'RESULT') throw new Error('결과 카드여야 함')
    expect(htn).toMatchObject({ checkup: null, showAdvice: false, prompt: { kind: 'MORE', focus: 'diastolic_bp' } })
    expect(htn.lines.map((l) => l.text)).toEqual(['수축기 혈압은 주의혈압 범위예요'])
    expect(dm).toMatchObject({ checkup: null, showAdvice: false, prompt: { kind: 'MORE', focus: 'hba1c' } })
    expect(dm.lines.map((l) => l.text)).toEqual(['공복혈당은 정상 범위예요'])
    expect(view.checkedOn).toBe('2026-05-10')
    // 기준표 행이 없어도 검진 줄이 보이니 건강 나이 아래 회색 줄도 (#211 성은 님 리뷰)
    expect(showsSurveyOnlyNote(htn)).toBe(true)
    expect(showsSurveyOnlyNote(dm)).toBe(true)
  })

  it('① bands만에 낮음(LOW)도 옴: 공복혈당만 50 · 수축기만 85 → "낮은 편이에요…" 줄, 병원 권유 없음 (12/1 현영 님)', () => {
    const view = buildPredictionView(
      latest({
        predictions: [dmModel, htnModel('LOW', 22)],
        metabolic_syndrome: { status: 'UNKNOWN', met_count: 0, missing: ['waist', 'triglyceride', 'hdl_cholesterol'] },
        checkup_bands: bands({ blood_pressure: { band: 'LOW', systolic_bp: 'LOW', diastolic_bp: null }, fasting_glucose: 'LOW' }),
      }),
    )
    if (view.kind !== 'RESULT') throw new Error('RESULT여야 함')
    const [htn, dm] = view.cards
    if (htn.kind !== 'RESULT' || dm.kind !== 'RESULT') throw new Error('결과 카드여야 함')
    expect(htn).toMatchObject({ checkup: null, showAdvice: false, prompt: { kind: 'MORE', focus: 'diastolic_bp' } })
    expect(htn.lines).toEqual([{ text: '수축기 혈압은 낮은 편이에요. 어지럼 같은 증상이 있으면 확인해 보세요', tone: 'CAUTION' }])
    expect(dm).toMatchObject({ checkup: null, showAdvice: false, prompt: { kind: 'MORE', focus: 'hba1c' } })
    expect(dm.lines).toEqual([{ text: GLUCOSE_BAND_TEXT.fasting_glucose.LOW, tone: 'CAUTION' }])
  })

  it('모델 높음 + 기준표 정상인데 주의혈압(125/78): 단계 한 줄은 "전단계 기준 아래", 검진 줄은 "주의혈압 범위" (#206 성은 님 리뷰)', () => {
    const view = buildPredictionView(
      latest({
        predictions: [dmModel, htnModel('HIGH', 70), htnCriteria('LOW')],
        checkup_bands: bands({ blood_pressure: { band: 'ELEVATED', systolic_bp: 'ELEVATED', diastolic_bp: 'NORMAL' } }),
      }),
    )
    if (view.kind !== 'RESULT' || view.cards[0].kind !== 'RESULT') throw new Error('고혈압 결과 카드여야 함')
    const htn = view.cards[0]
    expect(levelMessage(htn.model.level, htn.checkup?.level ?? null)).toBe(HIGH_MESSAGE_WITH_NORMAL_CHECKUP)
    expect(htn.lines.map((l) => l.text)).toEqual(['혈압은 주의혈압 범위예요'])
    expect(htn.showAdvice).toBe(false)
    expect(showsSurveyOnlyNote(htn)).toBe(true) // 기준표 행 + 검진 줄: 예전처럼 보임
  })

  it('② 기준표 행만(bands null = 오늘 기준 1년 넘은 검진): 행을 안 씀 → 검진 줄·권유 없음, 단계 한 줄 그대로, 링크 NONE', () => {
    const view = buildPredictionView(latest({ predictions: [dmModel, htnModel('HIGH', 66), htnCriteria('LOW')] }))
    if (view.kind !== 'RESULT' || view.cards[0].kind !== 'RESULT') throw new Error('고혈압 결과 카드여야 함')
    const htn = view.cards[0]
    expect(htn).toMatchObject({ checkup: null, lines: [], showAdvice: false, prompt: { kind: 'NONE', focus: 'systolic_bp' } })
    expect(levelMessage(htn.model.level, htn.checkup?.level ?? null)).toBe(LEVEL_MESSAGE.HIGH) // "최근 검진…" 문장이 아님
    expect(view.checkedOn).toBeNull()
    expect(showsSurveyOnlyNote(htn)).toBe(false) // 검진 줄이 없으니 회색 줄도 없음
  })

  it('관리 중 카드: 검진 줄만 (#203), 병원 권유·링크 없음', () => {
    const view = buildPredictionView(
      latest({
        predictions: [row({ id: 61, disease: 'DIABETES', method: 'CHECKUP_CRITERIA', score: null, level: 'CAUTION' }), htnCriteria('HIGH')],
        managed_diseases: ['DIABETES', 'HYPERTENSION'],
        metabolic_syndrome: { status: 'MET', met_count: 3, missing: [] },
        checkup_bands: bands({ blood_pressure: bp('HIGH'), fasting_glucose: 'PRE', hba1c: 'PRE' }),
      }),
    )
    if (view.kind !== 'RESULT') throw new Error('관리 중이어도 RESULT')
    expect(view.cards.map((c) => c.kind)).toEqual(['MANAGED', 'MANAGED'])
    expect(view.cards.map((c) => (c.kind === 'MANAGED' ? c.lines.map((l) => l.text) : []))).toEqual([
      ['혈압은 고혈압 범위예요'],
      ['공복혈당은 당뇨 전단계 범위예요', '당화혈색소는 당뇨 전단계 범위예요'],
    ])
    expect(view.metabolic?.status).toBe('MET')
  })

  it('당뇨 관리 중 + 검진 둘 다 정상(기준표 LOW, #203): "위험 낮음" 없이 검진 줄 + 관리 문구만 (#206 팀장님)', () => {
    const view = buildPredictionView(
      latest({
        predictions: [row({ id: 61, disease: 'DIABETES', method: 'CHECKUP_CRITERIA', score: null, level: 'LOW' }), htnModel('CAUTION')],
        managed_diseases: ['DIABETES'],
        checkup_bands: bands({ fasting_glucose: 'NORMAL', hba1c: 'NORMAL' }),
      }),
    )
    if (view.kind !== 'RESULT') throw new Error('RESULT여야 함')
    expect(view.cards[1]).toEqual({
      kind: 'MANAGED',
      disease: 'DIABETES',
      lines: [
        { text: '공복혈당은 정상 범위예요', tone: 'LOW' },
        { text: '당화혈색소는 정상 범위예요', tone: 'LOW' },
      ],
    })
  })

  it('나이 범위 밖: 일반 안내에 검진 카드(고혈압 → 당뇨 순) + 대사증후군. 병원 권유는 기준표 주의·높음이 하나라도 있으면', () => {
    const view = buildPredictionView(
      latest({
        skipped_reason: 'AGE_OUT_OF_RANGE',
        predictions: [row({ id: 61, disease: 'DIABETES', method: 'CHECKUP_CRITERIA', score: null, level: 'LOW' }), htnCriteria('CAUTION')],
        metabolic_syndrome: { status: 'NOT_MET', met_count: 1, missing: [] },
        checkup_bands: bands({ blood_pressure: { band: 'PRE', systolic_bp: 'ELEVATED', diastolic_bp: 'PRE' }, fasting_glucose: 'NORMAL', hba1c: 'NORMAL' }),
      }),
    )
    expect(view).toMatchObject({
      kind: 'GENERAL',
      reason: 'AGE_OUT_OF_RANGE',
      checkup: {
        checkedOn: '2026-05-10',
        lines: [{ text: '혈압은 고혈압 전단계 범위예요' }, { text: '공복혈당은 정상 범위예요' }, { text: '당화혈색소는 정상 범위예요' }],
        showAdvice: true,
      },
      metabolic: { status: 'NOT_MET' },
    })
  })

  it('나이 범위 밖 + 매우 높음이면 권유 생략, 검진이 없으면 검진 카드 없음', () => {
    const severe = buildPredictionView(
      latest({
        skipped_reason: 'AGE_OUT_OF_RANGE',
        predictions: [htnCriteria('HIGH')],
        checkup_bands: bands({ blood_pressure: bp('SEVERE') }),
      }),
    )
    expect(severe).toMatchObject({ checkup: { showAdvice: false } })
    expect(buildPredictionView(latest({ skipped_reason: 'AGE_OUT_OF_RANGE' }))).toMatchObject({ checkup: null, metabolic: null })
  })

  it('임신 중은 검진 카드·대사증후군 없이 일반 안내만 (서버가 null을 주지만 화면도 막음)', () => {
    const view = buildPredictionView(
      latest({
        skipped_reason: 'PREGNANT',
        metabolic_syndrome: { status: 'MET', met_count: 3, missing: [] },
        checkup_bands: bands({ blood_pressure: bp('HIGH') }),
      }),
    )
    expect(view).toEqual({ kind: 'GENERAL', reason: 'PREGNANT', isDiagnosed: false, checkup: null, metabolic: null })
  })

  it('checkup_bands 키가 없는 응답(#205 전 서버)은 null과 같음', () => {
    const view = buildPredictionView(latest({ predictions: [dmModel, htnModel('CAUTION'), htnCriteria('CAUTION')] }))
    expect(view.kind === 'RESULT' && view.cards[0].kind === 'RESULT' && view.cards[0].checkup).toBeNull()
  })
})

describe('60대 안내 줄 (12/7 특강 반영)', () => {
  const viewWith = (actual: number | null) =>
    buildPredictionView(
      latest({ predictions: [row({ health_age: actual === null ? null : age(null, null, actual) })] }),
    )
  it('예측할 때 60~69세면 보임', () => {
    expect(showsSixtiesNotice(viewWith(60))).toBe(true)
    expect(showsSixtiesNotice(viewWith(69))).toBe(true)
  })
  it('59세 이하나 건강 나이 행이 없으면 안 보임', () => {
    expect(showsSixtiesNotice(viewWith(59))).toBe(false)
    expect(showsSixtiesNotice(viewWith(null))).toBe(false)
  })
  it('일반 안내 화면에는 안 보임', () => {
    expect(showsSixtiesNotice(buildPredictionView(latest({ skipped_reason: 'AGE_OUT_OF_RANGE' })))).toBe(false)
  })
})

describe('국건영 출처 줄 (12/14 성은 님, #399 리뷰)', () => {
  it('모델 결과 카드가 하나라도 있으면 보임', () => {
    expect(showsSourceNotice(buildPredictionView(latest({ predictions: [row({ disease: 'HYPERTENSION' })], managed_diseases: ['DIABETES'] })))).toBe(true)
  })
  it('두 질환 다 관리 중이라 모델 결과가 없으면 안 보임 (화면은 RESULT)', () => {
    const both = buildPredictionView(latest({ managed_diseases: ['DIABETES', 'HYPERTENSION'] }))
    expect(both.kind).toBe('RESULT')
    expect(showsSourceNotice(both)).toBe(false)
  })
  it('일반 안내 화면에는 안 보임', () => {
    expect(showsSourceNotice(buildPredictionView(latest({ skipped_reason: 'AGE_OUT_OF_RANGE' })))).toBe(false)
  })
})

describe('factorsByDirection (12/7 올린 것 / 낮춘 것)', () => {
  const line = (feature: string, direction: 'UP' | 'DOWN') => ({ feature, direction, text: feature, years: null, yearsSpoken: null })

  it('올린 것 먼저, 낮춘 것 다음, 묶음 안 순서는 그대로', () => {
    const groups = factorsByDirection([line('a', 'DOWN'), line('b', 'UP'), line('c', 'UP')])
    expect(groups.map((g) => [g.direction, g.lines.map((l) => l.feature)])).toEqual([
      ['UP', ['b', 'c']],
      ['DOWN', ['a']],
    ])
  })

  it('한쪽만 있으면 그 묶음만, 비면 []', () => {
    expect(factorsByDirection([line('a', 'DOWN')]).map((g) => g.direction)).toEqual(['DOWN'])
    expect(factorsByDirection([])).toEqual([])
  })
})
