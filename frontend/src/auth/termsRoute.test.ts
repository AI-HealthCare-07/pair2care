import { describe, expect, it } from 'vitest'
import type { Agreement } from '../api/auth'
import { agreementOfSlug, PRIVACY_POLICY_PATH, PRIVACY_POLICY_SLUG, termsPath } from './termsRoute'

describe('약관 화면 주소', () => {
  const all: Agreement[] = ['TERMS', 'PRIVACY', 'SENSITIVE_HEALTH', 'MODEL_IMPROVEMENT', 'USAGE_ANALYTICS']

  it('5종 모두 주소로 갔다가 같은 종류로 돌아옴', () => {
    for (const agreement of all) expect(agreementOfSlug(termsPath(agreement).replace('/terms/', ''))).toBe(agreement)
  })

  it('처리방침 주소는 약관 5종과 겹치지 않음', () => {
    expect(all.map(termsPath)).not.toContain(PRIVACY_POLICY_PATH)
    expect(agreementOfSlug(PRIVACY_POLICY_SLUG)).toBeUndefined()
  })

  it('모르는 주소는 undefined', () => {
    expect(agreementOfSlug('nope')).toBeUndefined()
    expect(agreementOfSlug(undefined)).toBeUndefined()
  })
})
