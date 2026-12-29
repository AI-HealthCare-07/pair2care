// frontend/src/auth/terms.ts
// 약관 5종의 순서, 이름, 필수 여부 (api.md 2-1). 가입과 재동의 화면이 같이 씀

import type { Agreement } from '../api/auth'

export const TERMS: readonly { key: Agreement; label: string; required: boolean }[] = [
  { key: 'TERMS', label: '(필수) 이용약관', required: true },
  { key: 'PRIVACY', label: '(필수) 개인정보 수집 및 이용', required: true },
  { key: 'SENSITIVE_HEALTH', label: '(필수) 건강정보(민감정보) 처리', required: true },
  // 기본 해제, 안 해도 가입됨. 마이에서 켜고 끌 수 있음 (2-6, docs/feedback-loop.md)
  { key: 'MODEL_IMPROVEMENT', label: '(선택) 예측 모델과 식단 사진 분류 개선에 내 데이터 활용', required: false },
  // 기본 해제. 켠 회원만 화면을 연 횟수를 셈 (2-10)
  { key: 'USAGE_ANALYTICS', label: '(선택) 서비스 개선을 위한 이용 기록', required: false },
]

export const agreeAll = (value: boolean): Record<Agreement, boolean> => ({
  TERMS: value,
  PRIVACY: value,
  SENSITIVE_HEALTH: value,
  MODEL_IMPROVEMENT: value,
  USAGE_ANALYTICS: value,
})

export const hasRequired = (agreed: Record<Agreement, boolean>) => TERMS.every((t) => !t.required || agreed[t.key])
