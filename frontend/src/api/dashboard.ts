// frontend/src/api/dashboard.ts
// 7장 대시보드 중 기록 탭(S-19)이 쓰는 것
//  - 7-1 위험도 추이: 질환별로 주마다 마지막 예측 1개 (예측이 없는 주는 점이 빠짐)
//  - 7-2 항목별 그래프: bucket=day면 서버가 하루 평균으로 묶어 줌 (혈압은 수축기·이완기 각각)
//  - 7-3 요약: S-11 "이번 주 설문" 카드(weekly_survey_done, #213) + 맨 위 "나에게 맞춘 카드"(우선 질환, 이번 주 기록과 식단, S-18)

import type { Disease, HealthAge, RiskLevel } from './predictions'
import type { DailyLogType } from './healthLogs'
import { apiFetch, toApiError } from './client'

export interface TrendPoint {
  week_start: string // 그 주 월요일 (KST)
  score: number
  level: RiskLevel
  prediction_id: number // 5-3 상세(바뀐 응답)를 볼 때 씀
  criteria_level: RiskLevel | null
  health_age?: HealthAge | null // 그 점의 건강 나이 (5-2와 같은 계산, #214). 계산 못 하면 null, #214 전 서버엔 키 없음
}

export interface TrendSeries {
  disease: Disease
  managed: boolean // 진단받은 질환 → 추이 대신 관리 중
  points: TrendPoint[]
}

export interface DayPoint {
  date: string // "2026-11-18"
  value: number // 그날 평균
  value2: number | null // 혈압 이완기 평균
  count: number
}

const useMock = import.meta.env.VITE_USE_MOCK === 'true'

/** 7-1. 설문 전이어도 두 질환이 빈 points로 옴 */
export async function getRiskTrend(weeks: number, signal?: AbortSignal): Promise<TrendSeries[]> {
  // 가짜 모드에선 추이 막대는 숨기고, ?mock=managed일 때만 당뇨 관리 중 카드를 보여 줌
  if (useMock) return mockScenario === 'managed' ? [{ disease: 'DIABETES', managed: true, points: [] }] : []
  const res = await apiFetch(`/dashboard/risk-trend?weeks=${weeks}`, { signal, cache: 'no-store' })
  if (!res.ok) throw await toApiError(res)
  return ((await res.json()) as { series: TrendSeries[] }).series
}

/** 7-2 bucket=day: 기록이 있는 날만 점 (없는 날은 빠짐) */
export async function getDailyPoints(logType: DailyLogType, from: string, to: string, signal?: AbortSignal): Promise<DayPoint[]> {
  if (useMock) return []
  const query = new URLSearchParams({ log_type: logType, from, to, bucket: 'day' })
  const res = await apiFetch(`/dashboard/logs?${query}`, { signal, cache: 'no-store' })
  if (!res.ok) throw await toApiError(res)
  return ((await res.json()) as { points: DayPoint[] }).points
}

/** 7-3 latest_risk 한 줄: 최근 설문의 질환별 최신 MODEL 행 (5-2와 같은 기준). 관리 중 질환은 행이 없음 */
export interface SummaryRisk {
  disease: Disease
  score: number
  level: RiskLevel
  created_at: string
}

/** 7-3 logs[종류].vs_last_week 값 하나 (늘었다·줄었다만, 좋고 나쁨은 안 정함) */
export interface WeekChange {
  direction: 'UP' | 'DOWN' | 'SAME'
  difference: number
}

/**
 * 7-3 logs 한 종류 (이번 주 월~일, KST). 기록이 없는 종류는 키가 없음.
 * 걸음(하루 1행)은 days_logged·avg_value, 나머지는 count·avg_value·last_measured_at, 혈압 avg_value2, 음주·운동 total_value
 */
export interface SummaryLog {
  avg_value: number // 소수 첫째 자리
  avg_value2?: number
  count?: number
  days_logged?: number
  total_value?: number
  last_measured_at?: string
  /** 그 전 주 대비 (12/15, api.md 7-3). 혈압 systolic·diastolic, 음주·운동 total, 나머지 average. 비교 못 하면 null, 배포 전 응답엔 없음 */
  vs_last_week?: Partial<Record<'systolic' | 'diastolic' | 'total' | 'average', WeekChange>> | null
}

/** 7-3 meal: 음식을 고른 식단이 있는 날만 센 하루 평균. 기록한 날이 없으면 null */
export interface SummaryMeal {
  days_logged: number
  kcal_avg: number
  sodium_avg_mg: number
  sugar_avg_g?: number // 당뇨 식단 줄용 (12/11 추가, api.md 7-3). 서버 배포 전 응답엔 없어서 선택
}

/** 7-3 요약 중 화면이 쓰는 것 (나머지 필드는 api.md 7-3) */
export interface DashboardSummary {
  week_start: string
  weekly_survey_done: boolean // 그 주(월~일, KST)에 ONBOARDING·WEEKLY를 했으면 true. EDIT는 안 셈 (#213)
  weekly_record_done: boolean // 그 주 주간 기록(6-4)을 하나라도 저장했으면 true
  priority_disease: Disease | null // 먼저 보여 줄 질환: 관리 중 → 단계 높은 쪽 → 점수 높은 쪽 → 당뇨. 설문 전, 예측 실패면 null
  latest_risk: SummaryRisk[]
  managed_diseases: Disease[]
  logs: Partial<Record<DailyLogType, SummaryLog>>
  meal: SummaryMeal | null
}

/** 가짜 모드에서 "이번 주 설문 완료"를 보려면 true (개발용) */
let mockWeeklySurveyDone = false
export function setMockWeeklySurveyDone(done: boolean) {
  mockWeeklySurveyDone = done
}

/** 가짜 모드 7-3 경우 (기록 탭 주소 ?mock=이름). 모르는 이름은 normal */
export const MOCK_DASHBOARD_SCENARIOS = [
  'normal', // 고혈압 주의(예측 화면 normal과 같음) + 이번 주 혈압 기록, 식단
  'managed', // 당뇨 관리 중 + 고혈압 높음 → 관리 중 카드에 고혈압 한 줄, 혈당 기록 없음
  'activity', // 두 질환 낮음 → 이번 주 활동(걸음, 운동)
  'no_survey', // 설문 전 → 카드 없음
] as const
let mockScenario: (typeof MOCK_DASHBOARD_SCENARIOS)[number] = 'normal'
export function setMockDashboardScenario(name: string | null) {
  mockScenario = (MOCK_DASHBOARD_SCENARIOS as readonly string[]).includes(name ?? '') ? (name as typeof mockScenario) : 'normal'
}

const mockRisk = (disease: Disease, level: RiskLevel, score: number): SummaryRisk => ({
  disease,
  level,
  score,
  created_at: '2026-12-10T10:00:00+09:00',
})

/** 가짜 7-3 응답 (테스트에서도 씀) */
export function mockDashboardSummary(name: string, weeklySurveyDone: boolean): DashboardSummary {
  const base: DashboardSummary = {
    week_start: '2026-12-07',
    weekly_survey_done: weeklySurveyDone,
    weekly_record_done: false,
    priority_disease: 'HYPERTENSION',
    latest_risk: [mockRisk('DIABETES', 'LOW', 12), mockRisk('HYPERTENSION', 'CAUTION', 34)],
    managed_diseases: [],
    logs: {
      BLOOD_PRESSURE: {
        count: 4,
        avg_value: 131.2,
        avg_value2: 83.5,
        last_measured_at: '2026-12-10T07:40:00+09:00',
        vs_last_week: { systolic: { direction: 'DOWN', difference: 3.5 }, diastolic: { direction: 'SAME', difference: 0 } },
      },
    },
    meal: { days_logged: 3, kcal_avg: 1450.5, sodium_avg_mg: 2310, sugar_avg_g: 42.3 },
  }
  if (name === 'managed')
    return { ...base, priority_disease: 'DIABETES', managed_diseases: ['DIABETES'], latest_risk: [mockRisk('HYPERTENSION', 'HIGH', 61)] }
  if (name === 'activity')
    return {
      ...base,
      priority_disease: 'DIABETES',
      latest_risk: [mockRisk('DIABETES', 'LOW', 18), mockRisk('HYPERTENSION', 'LOW', 9)],
      logs: {
        STEPS: { days_logged: 3, avg_value: 6120, vs_last_week: { average: { direction: 'UP', difference: 820 } } },
        EXERCISE: { count: 2, avg_value: 30, total_value: 60, vs_last_week: null },
      },
    }
  if (name === 'no_survey') return { ...base, priority_disease: null, latest_risk: [], logs: {}, meal: null }
  return base
}

/** 7-3. week_start를 안 보내면 이번 주 */
export async function getDashboardSummary(signal?: AbortSignal): Promise<DashboardSummary> {
  if (useMock) return mockDashboardSummary(mockScenario, mockWeeklySurveyDone)
  const res = await apiFetch('/dashboard/summary', { signal, cache: 'no-store' })
  if (!res.ok) throw await toApiError(res)
  return (await res.json()) as DashboardSummary
}
