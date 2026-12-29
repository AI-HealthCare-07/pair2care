// frontend/src/survey/autoAdvance.test.ts
import { describe, expect, it } from 'vitest'
import { autoAdvanceTarget } from './autoAdvance'
import { SURVEY_DEFINITION_ONBOARDING as DEF } from './definition'

describe('autoAdvanceTarget (보기를 누르면 다음 문항으로, 12/4 성은 님 제안)', () => {
  it('고른 답의 건너뛰기 규칙대로 다음 문항: 10번 "있다" → 11번, "없다" → 14번', () => {
    expect(autoAdvanceTarget(DEF, {}, 'alcohol_ever', 2, 'MALE')).toBe('alcohol_frequency')
    expect(autoAdvanceTarget(DEF, {}, 'alcohol_ever', 1, 'MALE')).toBe('smoking_lifetime')
  })

  it('마지막 문항이면 넘기지 않음 (자동 제출 없음): 여성은 21번 임신, 남성은 20번 당뇨 진단', () => {
    expect(autoAdvanceTarget(DEF, {}, 'is_pregnant', false, 'FEMALE')).toBeNull()
    expect(autoAdvanceTarget(DEF, {}, 'is_diabetes_diagnosed', false, 'MALE')).toBeNull()
  })

  it('마지막 문항 앞은 넘김 (여성 20번 → 21번)', () => {
    expect(autoAdvanceTarget(DEF, {}, 'is_diabetes_diagnosed', false, 'FEMALE')).toBe('is_pregnant')
  })
})
