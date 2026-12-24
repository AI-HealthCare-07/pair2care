import { expect, it } from 'vitest'
import type { Challenge, ChallengeTemplate } from '../../api/challenges'
import { pickWalkChallenge } from './gardenWalk'

const templates: ChallengeTemplate[] = [
  { id: 1, title: '10분 걷기', category: 'WALK', default_times_per_week: 3 },
  { id: 2, title: '물 6잔 마시기', category: 'WATER', default_times_per_week: 5 },
]
const challenge = (id: number, templateId: number | null, extra: Partial<Challenge> = {}): Challenge => ({
  id, title: '걷기', challenge_template_id: templateId, status: 'ACTIVE', my_status: 'JOINED',
  this_week: { checked: 0, target: 3 }, checked_today: false, decision_required: false, mode: 'SOLO', ...extra,
})

it('걷기 습관만 고르고, 제목만 걷기인 직접 만든 챌린지는 고르지 않음', () => {
  expect(pickWalkChallenge([challenge(1, null), challenge(2, 2)], templates, '2026-12-23')).toBeNull()
  expect(pickWalkChallenge([challenge(1, null), challenge(3, 1)], templates, '2026-12-23')?.id).toBe(3)
})

it('짝꿍과 하는 걷기를 먼저 고르되, 짝꿍이 나가 고르는 중이면 혼자 하는 걷기', () => {
  expect(pickWalkChallenge([challenge(1, 1), challenge(2, 1, { mode: 'PAIR' })], templates, '2026-12-23')?.id).toBe(2)
  expect(pickWalkChallenge([challenge(1, 1), challenge(2, 1, { mode: 'PAIR', decision_required: true })], templates, '2026-12-23')?.id).toBe(1)
  expect(pickWalkChallenge([challenge(2, 1, { mode: 'PAIR', decision_required: true }), challenge(1, 1)], templates, '2026-12-23')?.id).toBe(1)
})

it('아직 시작하지 않은 걷기는 고르지 않음', () => {
  const tomorrow = challenge(2, 1, { mode: 'PAIR', starts_on: '2026-12-24' })
  expect(pickWalkChallenge([tomorrow, challenge(1, 1, { starts_on: '2026-12-23' })], templates, '2026-12-23')?.id).toBe(1)
  expect(pickWalkChallenge([tomorrow], templates, '2026-12-23')).toBeNull()
})
