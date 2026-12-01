import { describe, expect, it } from 'vitest'
import { weeklyChallengeRate } from './challengeRate'

const week = (checked: number, target: number) => ({ this_week: { checked, target } })

describe('이번 주 챌린지 달성률 (api.md 8-13)', () => {
  it('Σ 채운 칸 ÷ Σ 목표, 반올림', () => {
    expect(weeklyChallengeRate([week(2, 3), week(3, 7), week(1, 3)])).toEqual({ filled: 6, target: 13, percent: 46 })
  })

  it('목표를 넘긴 체크는 안 셈', () => {
    expect(weeklyChallengeRate([week(5, 3), week(0, 3)])).toEqual({ filled: 3, target: 6, percent: 50 })
  })

  it('정수 계산이라 0.5 경계도 올림 (23/40 = 57.5% → 58%)', () => {
    expect(weeklyChallengeRate([week(23, 40)])?.percent).toBe(58)
  })

  it('챌린지가 없으면 null', () => {
    expect(weeklyChallengeRate([])).toBeNull()
  })
})
