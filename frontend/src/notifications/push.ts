// frontend/src/notifications/push.ts
// 마이 "알림 켜기·끄기" (api.md 12-5, REQ-NOTI-003). 권한 요청은 버튼을 눌렀을 때만 부름

import { deleteSubscription, getVapidPublicKey, saveSubscription } from '../api/push'

/** 이 브라우저가 웹 푸시를 받을 수 있는지 (아이폰은 홈 화면 앱에서만 true) */
export function isPushSupported(): boolean {
  return 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window
}

/** VAPID 공개키(Base64URL)를 pushManager.subscribe가 받는 바이트로 */
export function urlBase64ToUint8Array(base64Url: string): Uint8Array<ArrayBuffer> {
  const padded = (base64Url + '='.repeat((4 - (base64Url.length % 4)) % 4)).replace(/-/g, '+').replace(/_/g, '/')
  const raw = atob(padded)
  const bytes = new Uint8Array(new ArrayBuffer(raw.length))
  for (let i = 0; i < raw.length; i += 1) bytes[i] = raw.charCodeAt(i)
  return bytes
}

/** 이 기기의 지금 구독 (없거나 지원 안 하면 null) */
export async function currentSubscription(): Promise<PushSubscription | null> {
  if (!isPushSupported()) return null
  const registration = await navigator.serviceWorker.getRegistration()
  return (await registration?.pushManager.getSubscription()) ?? null
}

export type PushState = 'on' | 'off' | 'blocked'

/** 마이에 보여 줄 상태. 아이폰은 기기 설정에서 알림을 꺼도 구독이 남아서 권한을 먼저 봄 (12/21 QA 44번) */
export async function pushState(): Promise<PushState> {
  if (!isPushSupported()) return 'off'
  if (Notification.permission === 'denied') return 'blocked'
  return (await currentSubscription()) ? 'on' : 'off'
}

export type EnableResult = 'enabled' | 'denied'

/** 권한 요청 → 구독 → 서버 저장. 사용자가 거절하면 'denied' (다시 물을 수 없어 설정 안내) */
export async function enablePush(): Promise<EnableResult> {
  // 공개키를 먼저 받음 : 서버에 키가 없으면(503) 권한 창을 띄우기 전에 멈춤 (#527 현지 리뷰)
  const publicKey = await getVapidPublicKey()
  const permission = await Notification.requestPermission()
  if (permission !== 'granted') return 'denied'
  const registration = await navigator.serviceWorker.ready
  const existing = await registration.pushManager.getSubscription()
  const subscription =
    existing ??
    (await registration.pushManager.subscribe({
      userVisibleOnly: true, // 사파리, 크롬 모두 조용한 푸시는 허용 안 함
      applicationServerKey: urlBase64ToUint8Array(publicKey),
    }))
  try {
    await saveSubscription(subscription.toJSON())
  } catch (error) {
    // 이번에 새로 만든 구독만 끊음 : 서버에 없는데 브라우저엔 남아 "알림 끄기"로 보이던 것 (#531 코드래빗)
    if (!existing) await subscription.unsubscribe().catch(() => undefined)
    throw error
  }
  return 'enabled'
}

/** 서버에서 지우고 브라우저 구독도 끊음. 서버 삭제가 실패해도 브라우저는 끊음 (남은 행은 발송 때 410으로 지워짐) */
export async function disablePush(): Promise<void> {
  const subscription = await currentSubscription()
  if (!subscription) return
  try {
    await deleteSubscription(subscription.endpoint)
  } finally {
    await subscription.unsubscribe()
  }
}
