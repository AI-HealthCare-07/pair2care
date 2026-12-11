// frontend/src/challenges/seoulToday.test.ts
import { describe, expect, it } from 'vitest'
import { checkChallenge, readChallenge, undoChallengeCheck } from '../api/challenges.mock'
import { dateInSeoul } from '../api/challenges'
import { msUntilNextSeoulDay } from './seoulToday'

describe('msUntilNextSeoulDay (KST 자정까지)', () => {
  it('KST 23:59:00이면 60초, KST 00:00:00이면 하루', () => {
    expect(msUntilNextSeoulDay(Date.parse('2026-12-11T23:59:00+09:00'))).toBe(60_000)
    expect(msUntilNextSeoulDay(Date.parse('2026-12-12T00:00:00+09:00'))).toBe(86_400_000)
  })
  it('UTC로 날짜가 달라도 KST 기준 (UTC 15:00 = KST 자정)', () => {
    expect(msUntilNextSeoulDay(Date.parse('2026-12-11T14:30:00Z'))).toBe(30 * 60_000)
  })
})

describe('체험 모드도 요청 날짜별로 기록 (지희 #353)', () => {
  it('어제 날짜로 체크하면 어제가 남고, 취소하면 빠짐. 오늘 체크 여부는 그대로', () => {
    const yesterday = dateInSeoul(-1)
    const todayBefore = readChallenge(2).myChecks.includes(dateInSeoul())
    undoChallengeCheck(2, yesterday)
    expect(readChallenge(2).myChecks).not.toContain(yesterday)
    checkChallenge(2, yesterday)
    expect(readChallenge(2).myChecks).toContain(yesterday)
    expect(readChallenge(2).myChecks.includes(dateInSeoul())).toBe(todayBefore)
    undoChallengeCheck(2, yesterday)
    expect(readChallenge(2).myChecks).not.toContain(yesterday)
  })
})
