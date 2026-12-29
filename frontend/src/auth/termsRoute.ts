// frontend/src/auth/termsRoute.ts
// 약관 전문 화면(/terms/:종류) 주소. 가입 화면 "보기"는 같은 글을 모달로, 마이 화면은 이 주소로 링크 (12/17)

import type { Agreement } from '../api/auth'

const SLUGS: Record<Agreement, string> = {
  TERMS: 'service',
  PRIVACY: 'privacy',
  SENSITIVE_HEALTH: 'health-data',
  MODEL_IMPROVEMENT: 'model-improvement',
  USAGE_ANALYTICS: 'usage-analytics',
}

/** 개인정보 처리방침 주소 조각. 동의를 받는 글이 아니라서 Agreement에 넣지 않음 (12/29) */
export const PRIVACY_POLICY_SLUG = 'privacy-policy'
export const PRIVACY_POLICY_PATH = `/terms/${PRIVACY_POLICY_SLUG}`

export const termsPath = (agreement: Agreement) => `/terms/${SLUGS[agreement]}`

/** 주소 조각 → 약관 종류. 모르는 주소면 undefined */
export function agreementOfSlug(slug: string | undefined): Agreement | undefined {
  return (Object.keys(SLUGS) as Agreement[]).find((agreement) => SLUGS[agreement] === slug)
}
