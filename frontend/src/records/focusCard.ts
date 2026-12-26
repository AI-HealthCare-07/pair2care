// frontend/src/records/focusCard.ts
// 기록 탭 맨 위 "나에게 맞춘 카드" (S-18 "고혈압·당뇨에 따라 먼저 보여줄 카드가 다름", 멘토링 제안 사용자별 대시보드)
//  - 7-3 요약 하나로 그림 (새 API 없음, 12/11 지연 님 의견)
//  - 우선 질환은 서버 priority_disease 그대로: 관리 중 → 단계 높은 쪽 → 점수 높은 쪽 → 당뇨
//  - 관리 중: S-09 관리 중 문장 그대로, 다른 질환이 주의·높음이면 한 줄 덧붙여 숨기지 않음
//  - 주의·높음: "혈당(혈압) 관리 지수 참고값이 △△예요" + S-09 단계별 한 줄 (진단 표현 없음)
//  - 낮음: 단계 문장 없이 이번 주 활동만. 7-3은 MODEL 행만 봐서 검진 수치가 높아도 낮음일 수 있음 (12/11 현지 결정)
//  - 기록 줄은 그 질환 탭(RECORD_TYPES trendDisease)의 이번 주 평균, 식단 줄은 고혈압 나트륨 %, 당뇨 당류 %
//    (7-3 sugar_avg_g, api.md 7-3. 서버 배포 전 응답엔 없어서 그땐 열량)
//  - 위험도 단계를 보여 주는 카드(주의·높음, 관리 중 + 다른 질환 단계)엔 의료 안내 한 줄 (AGENTS.md 5장, #359 현영 님 리뷰)

import type { DashboardSummary, SummaryLog, SummaryMeal } from '../api/dashboard'
import type { Disease, RiskLevel } from '../api/predictions'
import { MEDICAL_NOTICE_LINES } from '../components/common/medicalNoticeText'
import { formatAmount } from '../components/meal/mealFeedback'
import { DISEASE_LABEL, INDEX_NAME_BY_DISEASE, LEVEL_LABEL, LEVEL_MESSAGE, MANAGED_MESSAGE, MANAGED_TITLE } from '../prediction/labels'
import { RECORD_TYPES, type RecordType } from './recordTypes'
import { averageText } from './weekSummary'

/** 나트륨 하루 기준치 (api.md 10-9 daily_reference, S-23과 같은 값) */
export const DAILY_SODIUM_MG = 2000
/** 당류 하루 기준치 (api.md 10-9 daily_reference, S-23과 같은 값) */
export const DAILY_SUGAR_G = 100

export interface FocusLink {
  to: string
  label: string
}

export type FocusCard =
  | { kind: 'MANAGED'; disease: Disease; title: string; message: string; extra: string | null; record: FocusLink & { text: string }; meal: string | null; notice: string | null }
  | { kind: 'ELEVATED'; disease: Disease; title: string; message: string; record: FocusLink & { text: string }; meal: string | null; notice: string }
  | { kind: 'ACTIVITY'; title: string; lines: string[]; link: FocusLink; notice: null }

/** 카드 안 회색 한 줄. 화면 맨 아래 MedicalNotice와 같은 문장 */
export const CARD_NOTICE = MEDICAL_NOTICE_LINES.join(' ')

const typeOf = (match: (type: RecordType) => boolean): RecordType => RECORD_TYPES.find(match) as RecordType
const linkTo = (type: RecordType): FocusLink => ({ to: `/records/${type.kind}`, label: `${type.title} 기록 보기` })

/** 그 질환 탭의 이번 주 평균 한 줄 */
function recordLine(disease: Disease, logs: DashboardSummary['logs']): FocusLink & { text: string } {
  const type = typeOf((t) => t.trendDisease === disease)
  const log: SummaryLog | undefined = logs[type.logType]
  const text = log
    ? `이번 주 평균 ${averageText(type, log.avg_value, log.avg_value2 ?? null)} (${log.count ?? 0}번 기록)`
    : `이번 주 ${type.title} 기록이 아직 없어요.`
  return { text, ...linkTo(type) }
}

/** 식단 한 줄. 하루 기준치 %는 곱하기 먼저 하고 반올림 (challengeRate.ts와 같은 방식) */
export function mealLine(disease: Disease, meal: SummaryMeal | null): string | null {
  if (meal === null) return null
  const days = `식단 ${meal.days_logged}일 기록`
  if (disease === 'HYPERTENSION') {
    const percent = Math.round((meal.sodium_avg_mg * 100) / DAILY_SODIUM_MG)
    return `${days}, 하루 평균 나트륨 ${formatAmount(meal.sodium_avg_mg)}mg으로 하루 기준치의 ${percent}%예요.`
  }
  if (meal.sugar_avg_g != null) {
    const percent = Math.round((meal.sugar_avg_g * 100) / DAILY_SUGAR_G)
    return `${days}, 하루 평균 당류 ${formatAmount(meal.sugar_avg_g)}g으로 하루 기준치의 ${percent}%예요.`
  }
  return `${days}, 하루 평균 열량은 ${formatAmount(meal.kcal_avg)}kcal예요.`
}

/** 활동 카드 줄: 걸음(하루 1행이라 하루 평균), 운동(주간 합계) */
function activityLines(logs: DashboardSummary['logs']): { lines: string[]; link: FocusLink } {
  const steps = typeOf((t) => t.logType === 'STEPS')
  const exercise = typeOf((t) => t.logType === 'EXERCISE')
  const lines: string[] = []
  if (logs.STEPS) lines.push(`${steps.title} 하루 평균 ${formatAmount(Math.round(logs.STEPS.avg_value))}${steps.unit} (${logs.STEPS.days_logged ?? 0}일 기록)`)
  if (logs.EXERCISE) lines.push(`${exercise.title} 합계 ${formatAmount(logs.EXERCISE.total_value ?? 0)}${exercise.unit} (${logs.EXERCISE.count ?? 0}번 기록)`)
  if (lines.length === 0) lines.push(`이번 주 ${steps.title}와 ${exercise.title} 기록이 아직 없어요.`)
  return { lines, link: linkTo(steps) }
}

/** "주의예요", "높음이에요" (받침 있으면 이에요) */
function levelIs(level: RiskLevel): string {
  const label = LEVEL_LABEL[level]
  const last = label.charCodeAt(label.length - 1) - 0xac00
  return `${label}${last % 28 === 0 ? '예요' : '이에요'}`
}

export const isElevated = (level: RiskLevel) => level === 'CAUTION' || level === 'HIGH'

export function buildFocusCard(summary: DashboardSummary): FocusCard | null {
  const disease = summary.priority_disease
  if (disease === null) return null

  if (summary.managed_diseases.includes(disease)) {
    const other = summary.latest_risk.find((row) => row.disease !== disease && isElevated(row.level))
    return {
      kind: 'MANAGED',
      disease,
      title: `${DISEASE_LABEL[disease]} ${MANAGED_TITLE}`,
      message: MANAGED_MESSAGE,
      extra: other ? `${INDEX_NAME_BY_DISEASE[other.disease]} 참고값은 ${levelIs(other.level)}.` : null,
      record: recordLine(disease, summary.logs),
      meal: mealLine(disease, summary.meal),
      notice: other ? CARD_NOTICE : null,
    }
  }

  const row = summary.latest_risk.find((r) => r.disease === disease)
  if (!row) return null
  if (!isElevated(row.level)) return { kind: 'ACTIVITY', title: '이번 주 활동', ...activityLines(summary.logs), notice: null }
  return {
    kind: 'ELEVATED',
    disease,
    title: `${INDEX_NAME_BY_DISEASE[disease]} 참고값이 ${levelIs(row.level)}`,
    message: LEVEL_MESSAGE[row.level],
    record: recordLine(disease, summary.logs),
    meal: mealLine(disease, summary.meal),
    notice: CARD_NOTICE,
  }
}
