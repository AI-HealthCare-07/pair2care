// frontend/src/records/loadNextStep.ts
// 기록 탭 "이번 주는 이것 하나" 불러오기 : 최근 설문(3-2) → 해당하는 습관마다 5-4 → 가장 많이 낮아지는 것 하나 → 챌린지 주소
import { listChallenges, listChallengeTemplates } from '../api/challenges'
import { healthProfilesApi } from '../api/healthProfilesApi'
import type { Disease } from '../api/predictions'
import { predictionsApi } from '../api/predictionsApi'
import { nextStepCandidates, pickNextStep, type PickedStep } from './dashboardStory'

export interface LoadedStep extends PickedStep {
  to: string
  isDoing: boolean // 같은 습관 챌린지를 이미 하는 중이면 새로 만들지 않고 그 챌린지로
}

/** 권할 것이 없으면 null. 미리 계산이 하나라도 실패하면 오류 → 칸을 숨김 (나머지만 보고 "이것 하나"를 고르면 틀릴 수 있음) */
export async function loadNextStep(disease: Disease, signal: AbortSignal): Promise<LoadedStep | null> {
  const candidates = nextStepCandidates(await healthProfilesApi.getLatestHealthProfile())
  signal.throwIfAborted() // 설문을 기다리는 사이 화면을 떠났으면 5-4를 부르지 않음
  const tried = await Promise.all(candidates.map(async (step) => ({ step, results: await predictionsApi.simulateHabits(step.changes) })))
  const picked = pickNextStep(disease, tried)
  if (!picked) return null
  const [templates, challenges] = await Promise.all([listChallengeTemplates(signal), listChallenges(signal)])
  const template = templates.find((t) => t.category === picked.category)
  const doing = template && challenges.find((c) => c.challenge_template_id === template.id && c.status === 'ACTIVE' && c.my_status === 'JOINED')
  if (doing) return { ...picked, to: `/challenges/${doing.id}`, isDoing: true }
  return { ...picked, to: template ? `/challenges/new?template=${template.id}` : '/challenges/new', isDoing: false }
}
