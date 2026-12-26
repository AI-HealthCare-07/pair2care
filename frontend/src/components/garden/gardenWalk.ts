// 정원의 걷기는 따로 세지 않고 실제 걷기 챌린지 기록(api.md 8-9)을 씀
import type { Challenge, ChallengeTemplate } from '../../api/challenges'

/** 기본 습관 "걷기"로 만든 챌린지만 봄 (직접 쓴 제목으로 행동을 추정하지 않음, api.md 11-8). 여러 개면 짝꿍과 하는 것 먼저 */
export function pickWalkChallenge(challenges: Challenge[], templates: ChallengeTemplate[], today: string): Challenge | null {
  const walkIds = new Set(templates.filter(({ category }) => category === 'WALK').map(({ id }) => id))
  const walks = challenges.filter(({ challenge_template_id: id, starts_on: startsOn }) =>
    id != null && walkIds.has(id) && (!startsOn || startsOn <= today)) // 시작 전인 챌린지는 체크할 수 없음
  return walks.find(({ mode, decision_required }) => mode === 'PAIR' && !decision_required)
    ?? walks.find(({ decision_required }) => !decision_required) ?? walks[0] ?? null
}

/** 홈에서 체크하거나 취소한 챌린지(changed)가 이 걷기면 그 값으로 바꿈. 다른 챌린지면 그대로 */
export function walkAfterCheck<T>(walk: Challenge | T, changed: Challenge | null): Challenge | T {
  return changed && typeof walk === 'object' && walk !== null && 'id' in walk && walk.id === changed.id ? changed : walk
}
