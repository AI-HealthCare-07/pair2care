import { describe, expect, it } from 'vitest'
import type { Agreement } from '../api/auth'
import { agreementOfSlug, termsPath } from './termsRoute'

describe('약관 화면 주소', () => {
  it('4종 모두 주소로 갔다가 같은 종류로 돌아옴', () => {
    const all: Agreement[] = ['TERMS', 'PRIVACY', 'SENSITIVE_HEALTH', 'MODEL_IMPROVEMENT']
    for (const agreement of all) expect(agreementOfSlug(termsPath(agreement).replace('/terms/', ''))).toBe(agreement)
  })

  it('모르는 주소는 undefined', () => {
    expect(agreementOfSlug('nope')).toBeUndefined()
    expect(agreementOfSlug(undefined)).toBeUndefined()
  })
})
