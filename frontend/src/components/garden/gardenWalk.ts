// 정원의 걷기는 따로 세지 않고 실제 걷기 챌린지 기록(api.md 8-9, 8-11)을 씀
import type { Challenge, ChallengeProgress, ChallengeTemplate } from '../../api/challenges'

export interface GardenWalk {
  challenge: Challenge
  partner: ChallengeProgress['members'][number] | 'error' | null // error : 짝꿍 기록만 못 불러옴
}

/** 기본 습관 "걷기"로 만든 챌린지만 봄 (직접 쓴 제목으로 행동을 추정하지 않음, api.md 11-8). 여러 개면 짝꿍과 하는 것 먼저 */
export function pickWalkChallenge(challenges: Challenge[], templates: ChallengeTemplate[]): Challenge | null {
  const walkIds = new Set(templates.filter(({ category }) => category === 'WALK').map(({ id }) => id))
  const walks = challenges.filter(({ challenge_template_id: id }) => id != null && walkIds.has(id))
  return walks.find(({ mode, decision_required }) => mode === 'PAIR' && !decision_required)
    ?? walks.find(({ decision_required }) => !decision_required) ?? walks[0] ?? null
}
