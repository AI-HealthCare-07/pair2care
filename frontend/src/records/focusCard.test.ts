// frontend/src/records/focusCard.test.ts
// 기록 탭 맨 위 "나에게 맞춘 카드" 규칙 (S-18 질환별, api.md 7-3)

import { describe, expect, it } from 'vitest'
import { mockDashboardSummary, type DashboardSummary, type SummaryRisk } from '../api/dashboard'
import { buildFocusCard } from './focusCard'

const risk = (disease: SummaryRisk['disease'], level: SummaryRisk['level'], score = 30): SummaryRisk => ({
  disease,
  level,
  score,
  created_at: '2026-12-10T10:00:00+09:00',
})

const summary = (overrides: Partial<DashboardSummary> = {}): DashboardSummary => ({
  week_start: '2026-12-07',
  weekly_survey_done: true,
  weekly_record_done: false,
  priority_disease: null,
  latest_risk: [],
  managed_diseases: [],
  logs: {},
  meal: null,
  ...overrides,
})

describe('buildFocusCard 경우 나누기', () => {
  it('우선 질환이 없으면(설문 전, 예측 실패, 임신·나이 밖) 카드 없음', () => {
    expect(buildFocusCard(summary())).toBeNull()
  })

  it('우선 질환이 관리 중이면 latest_risk에 그 행이 없어도 관리 중 카드', () => {
    const card = buildFocusCard(summary({ priority_disease: 'HYPERTENSION', managed_diseases: ['HYPERTENSION'] }))
    expect(card).toMatchObject({ kind: 'MANAGED', disease: 'HYPERTENSION', title: '고혈압 관리 중', extra: null })
    expect(card).toMatchObject({ message: '이미 진단받은 질환은 관리 지수를 보여 드리지 않아요. 담당 의료진과 꾸준히 관리해 보세요.' })
  })

  it('관리 중인데 다른 질환이 주의, 높음이면 한 줄 덧붙임 (숨기지 않음), 낮음이면 없음', () => {
    const high = summary({ priority_disease: 'HYPERTENSION', managed_diseases: ['HYPERTENSION'], latest_risk: [risk('DIABETES', 'HIGH')] })
    expect(buildFocusCard(high)).toMatchObject({ extra: '혈당 관리 지수 참고값은 높음이에요.' })
    const caution = summary({ priority_disease: 'DIABETES', managed_diseases: ['DIABETES'], latest_risk: [risk('HYPERTENSION', 'CAUTION')] })
    expect(buildFocusCard(caution)).toMatchObject({ extra: '혈압 관리 지수 참고값은 주의예요.' })
    const low = summary({ priority_disease: 'DIABETES', managed_diseases: ['DIABETES'], latest_risk: [risk('HYPERTENSION', 'LOW')] })
    expect(buildFocusCard(low)).toMatchObject({ extra: null })
  })

  it('우선 질환이 주의, 높음이면 단계 카드 (위험도 참고값, 진단 표현 없음)', () => {
    const card = buildFocusCard(summary({ priority_disease: 'DIABETES', latest_risk: [risk('DIABETES', 'HIGH'), risk('HYPERTENSION', 'CAUTION')] }))
    expect(card).toMatchObject({ kind: 'ELEVATED', disease: 'DIABETES', title: '혈당 관리 지수 참고값이 높음이에요' })
    expect(card).toMatchObject({ message: '보건소나 병원에서 한 번 확인해 보길 권해요' })
    const caution = buildFocusCard(summary({ priority_disease: 'HYPERTENSION', latest_risk: [risk('HYPERTENSION', 'CAUTION')] }))
    expect(caution).toMatchObject({ kind: 'ELEVATED', title: '혈압 관리 지수 참고값이 주의예요' })
  })

  it('우선 질환 행을 못 찾으면(관리 중도 아님) 카드 없음', () => {
    expect(buildFocusCard(summary({ priority_disease: 'DIABETES', latest_risk: [risk('HYPERTENSION', 'HIGH')] }))).toBeNull()
  })

  it('우선 질환이 낮음이면 단계 문장 없이 이번 주 활동 카드 (행이 하나뿐이어도)', () => {
    const both = buildFocusCard(summary({ priority_disease: 'DIABETES', latest_risk: [risk('DIABETES', 'LOW', 20), risk('HYPERTENSION', 'LOW', 10)] }))
    expect(both).toMatchObject({ kind: 'ACTIVITY', title: '이번 주 활동' })
    expect(JSON.stringify(both)).not.toContain('낮음')
    const one = buildFocusCard(summary({ priority_disease: 'HYPERTENSION', latest_risk: [risk('HYPERTENSION', 'LOW')] }))
    expect(one).toMatchObject({ kind: 'ACTIVITY' })
  })
})

describe('맞춤 카드 의료 안내 한 줄 (AGENTS.md 5장, #359 현영 님 리뷰)', () => {
  const NOTICE = '의료 진단이 아닌 참고값이에요. 정확한 판단은 의사와 상담해 주세요.'

  it('위험도 단계를 보여 주는 카드엔 안내 (주의·높음 카드, 관리 중 + 다른 질환 단계 한 줄)', () => {
    const elevated = buildFocusCard(summary({ priority_disease: 'DIABETES', latest_risk: [risk('DIABETES', 'CAUTION')] }))
    expect(elevated).toMatchObject({ notice: NOTICE })
    const managedWithOther = buildFocusCard(summary({ priority_disease: 'HYPERTENSION', managed_diseases: ['HYPERTENSION'], latest_risk: [risk('DIABETES', 'HIGH')] }))
    expect(managedWithOther).toMatchObject({ notice: NOTICE })
  })

  it('단계를 안 보여 주는 카드엔 없음 (관리 중만, 낮음 활동 카드)', () => {
    const managed = buildFocusCard(summary({ priority_disease: 'HYPERTENSION', managed_diseases: ['HYPERTENSION'] }))
    expect(managed).toMatchObject({ notice: null })
    const activity = buildFocusCard(summary({ priority_disease: 'HYPERTENSION', latest_risk: [risk('HYPERTENSION', 'LOW')] }))
    expect(activity).toMatchObject({ notice: null })
  })
})

describe('buildFocusCard 줄 내용', () => {
  const htn = { priority_disease: 'HYPERTENSION' as const, latest_risk: [risk('HYPERTENSION', 'CAUTION')] }
  const dm = { priority_disease: 'DIABETES' as const, managed_diseases: ['DIABETES' as const] }

  it('기록 줄: 우선 질환 탭의 이번 주 평균과 횟수, 링크는 그 탭', () => {
    const card = buildFocusCard(summary({ ...htn, logs: { BLOOD_PRESSURE: { count: 4, avg_value: 131.2, avg_value2: 83.5 } } }))
    expect(card).toMatchObject({ record: { text: '이번 주 평균 131.2/83.5 mmHg (4번 기록)', to: '/records/blood-pressure', label: '혈압 기록 보기' } })
    const glucose = buildFocusCard(summary({ ...dm, logs: { BLOOD_GLUCOSE: { count: 2, avg_value: 132 } } }))
    expect(glucose).toMatchObject({ record: { text: '이번 주 평균 132 mg/dL (2번 기록)', to: '/records/blood-glucose', label: '혈당 기록 보기' } })
  })

  it('기록 줄: 이번 주 기록이 없으면 빈 문장 (다른 종류 기록은 안 봄)', () => {
    const card = buildFocusCard(summary({ ...dm, logs: { BLOOD_PRESSURE: { count: 1, avg_value: 120, avg_value2: 80 } } }))
    expect(card).toMatchObject({ record: { text: '이번 주 혈당 기록이 아직 없어요.', to: '/records/blood-glucose' } })
  })

  it('식단 줄: 고혈압은 나트륨 하루 평균과 하루 기준치 % (반올림), 당뇨는 열량, 식단 없으면 null', () => {
    const meal = { days_logged: 3, kcal_avg: 1450.5, sodium_avg_mg: 2310 }
    expect(buildFocusCard(summary({ ...htn, meal }))).toMatchObject({ meal: '식단 3일 기록, 하루 평균 나트륨 2,310mg으로 하루 기준치의 116%예요.' })
    expect(buildFocusCard(summary({ ...htn, meal: { ...meal, sodium_avg_mg: 1266.3 } }))).toMatchObject({
      meal: '식단 3일 기록, 하루 평균 나트륨 1,266.3mg으로 하루 기준치의 63%예요.',
    })
    expect(buildFocusCard(summary({ ...dm, meal }))).toMatchObject({ meal: '식단 3일 기록, 하루 평균 열량은 1,450.5kcal예요.' })
    expect(buildFocusCard(summary({ ...htn }))).toMatchObject({ meal: null })
  })

  it('식단 줄: 당뇨는 당류 하루 평균과 하루 기준치 100g 대비 % (반올림), 0g도 당류 줄', () => {
    const meal = { days_logged: 3, kcal_avg: 1450.5, sodium_avg_mg: 2310 }
    const line = (sugar_avg_g: number) => buildFocusCard(summary({ ...dm, meal: { ...meal, sugar_avg_g } }))
    expect(line(42.3)).toMatchObject({ meal: '식단 3일 기록, 하루 평균 당류 42.3g으로 하루 기준치의 42%예요.' })
    expect(line(42.5)).toMatchObject({ meal: '식단 3일 기록, 하루 평균 당류 42.5g으로 하루 기준치의 43%예요.' })
    expect(line(123.4)).toMatchObject({ meal: '식단 3일 기록, 하루 평균 당류 123.4g으로 하루 기준치의 123%예요.' })
    expect(line(0)).toMatchObject({ meal: '식단 3일 기록, 하루 평균 당류 0g으로 하루 기준치의 0%예요.' })
  })

  it('활동 카드: 걸음, 운동 줄과 걸음 탭 링크. 식단 줄 없음', () => {
    const low = { priority_disease: 'DIABETES' as const, latest_risk: [risk('DIABETES', 'LOW')], meal: { days_logged: 1, kcal_avg: 900, sodium_avg_mg: 1000 } }
    const both = buildFocusCard(summary({ ...low, logs: { STEPS: { days_logged: 3, avg_value: 6120 }, EXERCISE: { count: 2, avg_value: 30, total_value: 60 } } }))
    expect(both).toEqual({
      kind: 'ACTIVITY',
      title: '이번 주 활동',
      lines: ['걸음 수 하루 평균 6,120보 (3일 기록)', '운동 합계 60분 (2번 기록)'],
      link: { to: '/records/steps', label: '걸음 수 기록 보기' },
      notice: null,
    })
    expect(buildFocusCard(summary({ ...low, logs: { EXERCISE: { count: 1, avg_value: 20, total_value: 20 } } }))).toMatchObject({ lines: ['운동 합계 20분 (1번 기록)'] })
    expect(buildFocusCard(summary({ ...low }))).toMatchObject({ lines: ['이번 주 걸음 수와 운동 기록이 아직 없어요.'] })
  })
})

describe('가짜 모드 7-3 경우 (기록 탭 ?mock=)', () => {
  it('경우마다 카드 종류가 맞게 나옴, 모르는 이름은 normal', () => {
    expect(buildFocusCard(mockDashboardSummary('normal', false))).toMatchObject({ kind: 'ELEVATED', disease: 'HYPERTENSION' })
    expect(buildFocusCard(mockDashboardSummary('managed', false))).toMatchObject({ kind: 'MANAGED', disease: 'DIABETES', extra: '혈압 관리 지수 참고값은 높음이에요.' })
    expect(buildFocusCard(mockDashboardSummary('activity', false))).toMatchObject({ kind: 'ACTIVITY' })
    expect(buildFocusCard(mockDashboardSummary('no_survey', false))).toBeNull()
    expect(mockDashboardSummary('없는 이름', true)).toEqual(mockDashboardSummary('normal', true))
  })

  it('이번 주 설문 완료 값은 그대로 넘김 (S-11 카드)', () => {
    expect(mockDashboardSummary('normal', true).weekly_survey_done).toBe(true)
    expect(mockDashboardSummary('managed', false).weekly_survey_done).toBe(false)
  })
})
