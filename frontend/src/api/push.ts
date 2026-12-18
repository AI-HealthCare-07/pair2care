// frontend/src/api/push.ts
// 12-5 웹 푸시 구독 저장과 삭제. 권한 요청과 브라우저 구독은 notifications/push.ts가 함

import { apiFetch, toApiError } from './client'

/** 서비스 워커 구독에 쓰는 공개키. 서버에 키가 없으면 503 ("준비 중") */
export async function getVapidPublicKey(): Promise<string> {
  const res = await apiFetch('/push-subscriptions/vapid-public-key')
  if (!res.ok) throw await toApiError(res)
  return ((await res.json()) as { public_key: string }).public_key
}

/** 브라우저 PushSubscription.toJSON() 그대로 보냄. 새 기기 201, 같은 기기 다시 켜면 200 */
export async function saveSubscription(subscription: PushSubscriptionJSON): Promise<void> {
  const res = await apiFetch('/push-subscriptions', { method: 'POST', body: JSON.stringify(subscription) })
  if (!res.ok) throw await toApiError(res)
}

/** 이 기기 푸시 끄기 → 204 */
export async function deleteSubscription(endpoint: string): Promise<void> {
  const res = await apiFetch('/push-subscriptions', { method: 'DELETE', body: JSON.stringify({ endpoint }) })
  if (!res.ok) throw await toApiError(res)
}
