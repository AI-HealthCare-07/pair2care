// frontend/src/api/consents.ts
// 2-6 동의 내역. 마이에서 선택 동의 켜기·끄기, 약관이 바뀐 뒤 재동의에 씀

import { apiFetch, toApiError } from './client'
import { TERMS_VERSION, type Agreement } from './auth'

const useMock = import.meta.env.VITE_USE_MOCK === 'true'

export interface ConsentStatus {
  agreement: Agreement
  version: string | null      // 한 번도 답하지 않은 선택 동의는 null
  is_agreed: boolean
  agreed_at: string | null
  current_version: string
}

/** 2-6 GET: 5종 현재 상태 */
export async function getConsents(): Promise<ConsentStatus[]> {
  if (useMock) return []
  const res = await apiFetch('/users/me/consents')
  if (!res.ok) throw await toApiError(res)
  return ((await res.json()) as { items: ConsentStatus[] }).items
}

/** 2-6 POST: 새 행을 쌓음. 필수 동의 철회는 422 (탈퇴로 안내), 약관 버전이 다르면 409 */
export async function saveConsent(agreement: Agreement, isAgreed: boolean): Promise<ConsentStatus> {
  const body = { agreement, version: TERMS_VERSION, is_agreed: isAgreed }
  if (useMock) return { ...body, agreed_at: null, current_version: TERMS_VERSION }
  const res = await apiFetch('/users/me/consents', { method: 'POST', body: JSON.stringify(body) })
  if (!res.ok) throw await toApiError(res)
  return (await res.json()) as ConsentStatus
}

let isMockReconsented = false // 가짜 모드에서 동의하면 다음 화면으로 넘어가게

/** 2-6 GET: 필수 약관 중 옛 버전에 동의한 것이 있는지. 가짜 모드는 ?mock=RECONSENT로 열면 true */
export async function readNeedsReconsent(): Promise<boolean> {
  if (useMock) return !isMockReconsented && new URLSearchParams(window.location.search).get('mock') === 'RECONSENT'
  const res = await apiFetch('/users/me/consents')
  if (!res.ok) throw await toApiError(res)
  return ((await res.json()) as { needs_reconsent: boolean }).needs_reconsent
}

/**
 * 재동의 저장. 서버가 하나씩만 받아서 차례로 보냄.
 * 선택 동의를 먼저 보냄 : 필수 3종이 먼저 끝나면 needs_reconsent가 꺼져서, 중간에 실패한 선택 동의를 다시 물을 수 없음.
 * 실패하면 처음부터 다시 보내도 됨 (행을 쌓고 최신 것만 봄)
 */
export async function saveReconsent(agreed: Record<Agreement, boolean>): Promise<void> {
  for (const agreement of ['MODEL_IMPROVEMENT', 'USAGE_ANALYTICS', 'TERMS', 'PRIVACY', 'SENSITIVE_HEALTH'] as const) {
    await saveConsent(agreement, agreed[agreement])
  }
  isMockReconsented = true
}
