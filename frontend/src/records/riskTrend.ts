// frontend/src/records/riskTrend.ts
// 기록 탭 위험도 추이 카드(Figma M07 "고혈압 위험도 추이") 규칙 — 순수 함수
//  - "낮아졌어요", "높아졌어요"는 막대와 5-3 previous.change가 같은 쪽으로 움직였을 때만, 달라진 응답과 같이 (REQ-NFR-003, api.md 5-3, 7-1)
//  - 인과 표현("~해서 낮아졌어요")은 쓰지 않고, 달라진 응답을 나란히 보여 줌
//  - 달라진 응답은 항목마다 한 줄씩 (이름 | 전 → 후). 한 문단으로 이어 쓰면 읽기 어려워서 바꿈 (12/4 현지 님 제안)

import type { Disease, ChangedInput, ModelPredictionDetail, CheckupPredictionDetail } from '../api/predictions'
import type { DashboardSummary, TrendPoint, TrendSeries } from '../api/dashboard'
import { SURVEY_DEFINITION_ONBOARDING } from '../survey/definition'
import { healthAgeLine } from '../prediction/healthAge'
import { INDEX_NAME } from '../prediction/labels'
import { weekStartOf } from '../challenges/progress'
import { todayKst } from '../components/meal/mealSlots'

export const TREND_WEEKS = 4 // Figma M07: 1주차~4주차

/** 추이 자리에 무엇을: 진단받은 질환은 추이 대신 관리 중 카드(S-18, 12/11 지연 님), 예측이 있으면 추이, 아니면 숨김 */
export function trendCardKind(series: TrendSeries | undefined): 'MANAGED' | 'TREND' | null {
  if (!series) return null
  if (series.managed) return 'MANAGED'
  return series.points.length > 0 ? 'TREND' : null
}

/**
 * 기록 탭 맨 위에 둘 추이의 질환 (12/26). 먼저 보여 줄 질환(맞춤 카드와 같음)이고, 그 질환이 관리 중이면 막대가 없어서 다른 질환.
 * 설문 전이거나 둘 다 관리 중이거나, 최근 설문으로 계산한 결과(latest_risk)가 없으면 null (임신, 나이 범위 밖 : 지난 결과를 "지금 단계"로 말하지 않게)
 */
export function topTrendDisease({ priority_disease, managed_diseases, latest_risk }: Pick<DashboardSummary, 'priority_disease' | 'managed_diseases' | 'latest_risk'>): Disease | null {
  if (priority_disease === null) return null
  const other: Disease = priority_disease === 'DIABETES' ? 'HYPERTENSION' : 'DIABETES'
  return [priority_disease, other].find((disease) => !managed_diseases.includes(disease) && latest_risk.some((row) => row.disease === disease)) ?? null
}

/**
 * 관리 중일 때 추이 자리 한 줄. 맨 위 맞춤 카드 제목이 이미 "○○ 관리 중"이라 같은 말을 되풀이하지 않고,
 * 이 자리에 왜 막대가 없는지만 말함 (#359 지연 님). 진단받은 질환은 예측하지 않음 (api.md 5-0 managed_diseases)
 */
export const MANAGED_TREND_NOTE = `관리 중인 질환이라 ${INDEX_NAME} 추이를 따로 계산하지 않아요.`

/** "2026-11-16" → "11/16 주" */
export function weekLabel(weekStart: string): string {
  const [, month, day] = weekStart.split('-').map(Number)
  return `${month}/${day} 주`
}

/**
 * "최근 4주" 칸 4개 : 이번 주(KST)까지 거슬러 4주, 예측 없는 주는 point null (빈 칸).
 * 막대 하나만 떠 있으면 뭘 보는 건지 모르겠다는 의견 (12/18 지연)
 */
export function trendSlots(points: TrendPoint[], today: string = todayKst()): { weekStart: string; point: TrendPoint | null }[] {
  const lastPoint = points[points.length - 1]?.week_start
  const thisWeek = weekStartOf(today)
  const end = lastPoint && lastPoint > thisWeek ? lastPoint : thisWeek // 서버 시각이 앞설 때도 마지막 점은 보이게
  const byWeek = new Map(points.map((p) => [p.week_start, p]))
  return Array.from({ length: TREND_WEEKS }, (_, i) => {
    const day = new Date(end + 'T00:00:00Z')
    day.setUTCDate(day.getUTCDate() - 7 * (TREND_WEEKS - 1 - i))
    const weekStart = day.toISOString().slice(0, 10)
    return { weekStart, point: byWeek.get(weekStart) ?? null }
  })
}

/** 막대 높이 % (점수 0~100, 너무 낮아도 막대가 보이게 최소 6%) */
export function barPercent(score: number): number {
  return Math.max(6, Math.min(100, score))
}

export type ScoreChange = 'UP' | 'DOWN'

/** 마지막 점이 바로 앞 점과 다르면 그 예측 id와 막대 방향 (5-3에서 달라진 응답을 읽음), 같거나 한 점이면 null */
export function movedPrediction(points: TrendPoint[]): { id: number; change: ScoreChange } | null {
  if (points.length < 2) return null
  const [before, last] = points.slice(-2)
  if (last.score === before.score) return null
  return { id: last.prediction_id, change: last.score < before.score ? 'DOWN' : 'UP' }
}

/** 첫 줄 문구 (기록 탭 추이 카드, S-09 "지난번과 비교"에 같이 씀). 서버 display_text.py _CHANGE_TITLE과 같은 글 (12/9 성은 님 확정) */
export const CHANGE_TITLE: Record<ScoreChange, string> = {
  DOWN: `지난번보다 ${INDEX_NAME}가 낮아졌어요.`,
  UP: `지난번보다 ${INDEX_NAME}가 높아졌어요.`,
}

export interface ChangeNote {
  change: ScoreChange
  rows: ChangeRow[]
}

/** 달라진 응답 한 줄: 체중 | 80.6 → 79.5kg */
export interface ChangeRow {
  name: string
  before: string
  after: string
}

/**
 * 문구와 같이 보여 줄 달라진 응답 줄들. 방향은 서버 previous.change(UP, DOWN)로만 정함, SAME이나 null이면 문구 없음 (api.md 5-3)
 * 막대는 주별 마지막 점끼리라 5-3 기준(이전 설문)과 어긋날 수 있음 → 추이 카드는 막대 방향과 같을 때만 띄움 (#147 현영 님 리뷰)
 * 예) 1주차 60 → 2주차 WEEKLY 50 → 같은 주 EDIT 58: 막대는 내려갔는데 change는 UP → 문구 없음
 */
export function changeNote(detail: ModelPredictionDetail | CheckupPredictionDetail): ChangeNote | null {
  if (detail.method !== 'MODEL') return null
  const change = detail.previous?.change
  if (change !== 'UP' && change !== 'DOWN') return null
  const rows = changedInputRows(detail.changed_inputs ?? [])
  return rows.length > 0 ? { change, rows } : null
}

// changed_inputs에 오는 설문 값 12개 (서버 SURVEY_INPUT_FIELDS)의 짧은 이름
const INPUT_NAME: Record<string, string> = {
  height_cm: '키',
  weight_kg: '체중',
  father_diabetes_history: '아버지 당뇨',
  mother_diabetes_history: '어머니 당뇨',
  sibling_diabetes_history: '형제자매 당뇨',
  father_hypertension_history: '아버지 고혈압',
  mother_hypertension_history: '어머니 고혈압',
  sibling_hypertension_history: '형제자매 고혈압',
  alcohol_frequency: '술 마시는 횟수',
  alcohol_amount: '한 번에 마시는 양',
  smoking_current: '일반담배',
  heated_tobacco: '궐련형 전자담배',
}
const UNIT: Record<string, string> = { height_cm: 'cm', weight_kg: 'kg' }
// 설문에서 건너뛴 문항은 비해당 8로 저장되는데 보기에 없어서 숫자 8로 보였음 (#322 성은 님).
// 서버 display_text.py _NOT_APPLICABLE_LABEL과 같은 글 (챗봇과 화면이 같은 문장)
const NOT_APPLICABLE = 8
export const NOT_APPLICABLE_LABEL: Record<string, string> = {
  alcohol_frequency: '마셔 본 적 없음',
  alcohol_amount: '최근 1년 안 마심',
  smoking_current: '피운 적 없음',
}

/** 값 하나를 설문 보기 문구로 (보기가 없는 키·체중은 숫자+단위) */
function answerText(field: string, value: ChangedInput['before']): string {
  if (value === null) return '응답 없음'
  if (value === NOT_APPLICABLE && NOT_APPLICABLE_LABEL[field]) return NOT_APPLICABLE_LABEL[field]
  const question = SURVEY_DEFINITION_ONBOARDING.questions.find((q) => q.field === field)
  const option = question?.options?.find((o) => o.value === value)
  if (option) return option.label
  return `${value}${UNIT[field] ?? ''}`
}

/** 항목마다 한 줄 { 체중, 80, 78.2kg } (모르는 항목은 건너뜀) */
export function changedInputRows(changes: ChangedInput[]): ChangeRow[] {
  return changes
    .filter((change) => INPUT_NAME[change.feature])
    .map((change) => {
      const before = answerText(change.feature, change.before)
      const after = answerText(change.feature, change.after)
      // 숫자 항목은 단위를 뒤에 한 번만: "80 → 78.2kg"
      const unit = UNIT[change.feature]
      const shortBefore = unit && before.endsWith(unit) ? before.slice(0, -unit.length) : before
      return { name: INPUT_NAME[change.feature], before: shortBefore, after }
    })
}

/**
 * 추이 카드 아래 건강 나이 한 줄 (11/30 데모 점검 4, api.md 7-1 health_age).
 * 보이는 막대 중 건강 나이가 있는 첫 점 → 마지막 점. 평가 말 없이 사실만 ("좋아졌어요" X, REQ-NFR-003).
 *  - 다르면 "건강 나이 60대 → 50대 수준", 같으면 "건강 나이 50대 수준 그대로"
 *  - 마지막 점에 건강 나이가 없거나, 건강 나이가 있는 점이 하나뿐이면 숨김 (한 점은 S-09에 이미 있음)
 */
export function healthAgeTrendText(points: TrendPoint[]): string | null {
  const known = points.filter((p) => healthAgeLine(p.health_age ?? null))
  const last = points[points.length - 1]
  if (known.length < 2 || known[known.length - 1] !== last) return null
  const first = healthAgeLine(known[0].health_age ?? null)!.level
  const now = healthAgeLine(last.health_age ?? null)!.level
  if (first === now) return `건강 나이 ${now} 그대로`
  return `건강 나이 ${first.replace(' 수준', '')} → ${now}`
}
