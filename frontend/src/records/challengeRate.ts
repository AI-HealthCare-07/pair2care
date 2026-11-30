// frontend/src/records/challengeRate.ts
// 기록 탭 "이번 주 챌린지 달성률" 계산 · api.md 8-13 (7-3 challenge와 같은 식)
//  - 챌린지마다 min(이번 주 체크, 목표) → 목표를 넘긴 체크는 안 셈 (8-11 함께 채운 칸과 같은 규칙)
//  - 달성률 = Σ 채운 칸 ÷ Σ 목표

import type { Challenge } from '../api/challenges'

export interface ChallengeRate {
  filled: number
  target: number
  percent: number // 0~100 정수
}

/** 참여 중인 챌린지가 없거나 목표 합이 0이면 null */
export function weeklyChallengeRate(challenges: Pick<Challenge, 'this_week'>[]): ChallengeRate | null {
  let filled = 0
  let target = 0
  for (const { this_week } of challenges) {
    filled += Math.min(this_week.checked, this_week.target)
    target += this_week.target
  }
  if (target === 0) return null
  return { filled, target, percent: Math.round((filled * 100) / target) } // 곱하기 먼저: 23/40이 57.4999…로 57%가 되는 오차 방지 (#172 현지 리뷰)
}
