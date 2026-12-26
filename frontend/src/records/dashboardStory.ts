// frontend/src/records/dashboardStory.ts
// 기록 탭 맨 위 세 칸 "지금 어때요 → 무엇이 달라졌나요 → 그래서 이것 하나" 규칙 — 순수 함수 (12/26 지연 "그래프를 봐도 그래서 뭐 어쩌라고")
//  - "낮아졌어요"는 다시 계산한 결과(5-3 change)가 있을 때만, 달라진 응답과 같이 (REQ-NFR-003)
//  - 이것 하나는 5-4로 미리 계산한 예상. "비슷한 조건의 사람들 기준 예상"으로만 말하고 효과를 약속하지 않음 (REQ-PRED-003)

import type { SummaryLog, TrendPoint, WeekChange } from '../api/dashboard'
import type { HealthProfile } from '../api/healthProfiles'
import type { Disease, RiskLevel, SimulationChanges, SimulationResult } from '../api/predictions'
import type { ChallengeCategory } from '../api/challenges'
import { INDEX_NAME_BY_DISEASE, LEVEL_LABEL } from '../prediction/labels'
import { SURVEY_DEFINITION_ONBOARDING } from '../survey/definition'
import type { ChangeNote } from './riskTrend'
import type { RecordType } from './recordTypes'
import { averageText, vsLastWeekLabel } from './weekSummary'

const RANK: Record<RiskLevel, number> = { LOW: 0, CAUTION: 1, HIGH: 2 }

/** 첫 칸 제목. 낮아졌다, 높아졌다는 note가 있을 때만 (없으면 지금 단계만) */
export function storyTitle(disease: Disease, points: TrendPoint[], note: ChangeNote | null): string {
  const name = INDEX_NAME_BY_DISEASE[disease]
  const last = points[points.length - 1]
  if (!note) return `${name}는 지금 ${LEVEL_LABEL[last.level]} 단계예요`
  const steps = RANK[points[points.length - 2].level] - RANK[last.level]
  if (note.change === 'DOWN') return steps > 0 ? `${name}가 ${LEVEL_LABEL[last.level]} 단계로 내려왔어요` : `지난번보다 ${name}가 낮아졌어요`
  return steps < 0 ? `${name}가 ${LEVEL_LABEL[last.level]} 단계로 올라갔어요` : `지난번보다 ${name}가 높아졌어요`
}

const DIRECTION: Record<WeekChange['direction'], string> = { UP: '높아요', DOWN: '낮아요', SAME: '' }

/** 이번 주 기록 한 줄 { 131/84 mmHg, 지난주 월~토보다 4 낮아요 }. 혈압은 수축기로 비교. 좋고 나쁨은 말하지 않음 (api.md 7-3) */
export function weekRecord(type: RecordType, log: SummaryLog | undefined, today: string): { value: string; versus: string | null } | null {
  if (!log) return null
  const change = log.vs_last_week?.systolic ?? log.vs_last_week?.average
  const name = type.logType === 'BLOOD_PRESSURE' ? '수축기가 ' : ''
  const amount = change && Math.round(change.difference)
  const versus = !change ? null : change.direction === 'SAME' || amount === 0 ? '지난주와 비슷해요' : `${name}${vsLastWeekLabel(today)} ${amount} ${DIRECTION[change.direction]}`
  return { value: averageText(type, log.avg_value, log.avg_value2 ?? null), versus }
}

export interface NextStep {
  title: string // "술 마시는 횟수를 줄여 볼까요?"
  detail: string // "주 2~3회 → 월 2~4회"
  category: ChallengeCategory
  changes: SimulationChanges
}

const WEIGHT_STEP_KG = 2
const MIN_BMI = 23 // 이보다 낮으면 체중 줄이기를 권하지 않음 (대한비만학회 과체중 기준)
const MIN_WEIGHT_KG = 25 // 5-4가 받는 가장 낮은 체중. 이보다 낮게 보내면 422라 칸 전체가 숨겨짐
const CURRENT_SMOKING = [1, 2]
const NOT_SMOKING = 3
const LOWEST_DRINKING_STEP = 4 // 월 2~4회부터 한 단계씩 줄여 봄. 월 1회 정도 아래는 권하지 않음

const drinkingLabel = (value: number) => SURVEY_DEFINITION_ONBOARDING.questions.find((q) => q.field === 'alcohol_frequency')?.options?.find((o) => o.value === value)?.label ?? ''

/** 최근 설문에서 이 사람에게 해당하는 습관만 (S-10 "나에게 해당하는 습관만") */
export function nextStepCandidates(profile: HealthProfile): NextStep[] {
  const steps: NextStep[] = []
  const smoking: SimulationChanges = {}
  if (CURRENT_SMOKING.includes(Number(profile.smoking_current))) smoking.smoking_current = NOT_SMOKING
  if (CURRENT_SMOKING.includes(Number(profile.heated_tobacco))) smoking.heated_tobacco = NOT_SMOKING
  if (Object.keys(smoking).length > 0) steps.push({ title: '담배를 쉬어 볼까요?', detail: '지금 피움 → 피우지 않음', category: 'NO_SMOKING', changes: smoking })

  const drinking = Number(profile.alcohol_frequency)
  if (drinking >= LOWEST_DRINKING_STEP && drinking <= 6)
    steps.push({
      title: '술 마시는 날을 줄여 볼까요?',
      detail: `${drinkingLabel(drinking)} → ${drinkingLabel(drinking - 1)}`,
      category: 'LESS_ALCOHOL',
      changes: { alcohol_frequency: drinking - 1 },
    })

  const weight = Number(profile.weight_kg)
  const height = Number(profile.height_cm) / 100
  const target = Math.round((weight - WEIGHT_STEP_KG) * 10) / 10
  if (height > 0 && target >= MIN_WEIGHT_KG && (weight - WEIGHT_STEP_KG) / height ** 2 >= MIN_BMI) {
    // 칸 제목이 "이번 주는 이것 하나"라 일주일에 2kg을 빼라는 말로 읽히지 않게 (#668 성은 리뷰)
    steps.push({ title: `체중 ${WEIGHT_STEP_KG}kg 줄이기를 시작해 볼까요?`, detail: `${weight} → ${target}kg, 천천히 줄여도 괜찮아요`, category: 'WEIGHT', changes: { weight_kg: target } })
  }
  return steps
}

/** 고혈압은 금연해도 점수가 거의 안 바뀌어서 따로 안내함 (api.md 5-4) */
export const isBarelyChanged = (disease: Disease, category: ChallengeCategory) => disease === 'HYPERTENSION' && category === 'NO_SMOKING'

export interface PickedStep extends NextStep {
  result: SimulationResult
}

/** 예상이 가장 많이 낮아지는 것 하나. 하나도 안 낮아지면 null (칸을 숨김) */
export function pickNextStep(disease: Disease, tried: { step: NextStep; results: SimulationResult[] }[]): PickedStep | null {
  const drop = (result: SimulationResult) => result.before.score - result.after.score
  return tried
    .flatMap(({ step, results }) => results.filter((r) => r.disease === disease && drop(r) > 0).map((result) => ({ ...step, result })))
    .reduce<PickedStep | null>((best, next) => (best === null || drop(next.result) > drop(best.result) ? next : best), null)
}
