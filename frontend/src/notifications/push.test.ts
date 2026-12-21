import { afterEach, describe, expect, it, vi } from 'vitest'
import { pushState, urlBase64ToUint8Array } from './push'

describe('VAPID 공개키 바꾸기', () => {
  it('Base64URL(패딩 없음)을 원래 바이트로', () => {
    // "hi?>" → base64 "aGk/Pg==" → base64url "aGk_Pg"
    expect(Array.from(urlBase64ToUint8Array('aGk_Pg'))).toEqual([104, 105, 63, 62])
  })
})

describe('이 기기의 알림 상태', () => {
  afterEach(() => vi.unstubAllGlobals())

  function device(permission: NotificationPermission, subscription: object | null) {
    vi.stubGlobal('Notification', { permission })
    vi.stubGlobal('window', { PushManager: {}, Notification: {} })
    vi.stubGlobal('navigator', { serviceWorker: { getRegistration: async () => ({ pushManager: { getSubscription: async () => subscription } }) } })
  }

  it('구독이 남아 있어도 기기에서 막았으면 막힘 (아이폰, 12/21 QA 44번)', async () => {
    device('denied', {})
    expect(await pushState()).toBe('blocked')
  })

  it('허용했으면 구독이 있는지로 켬, 끔', async () => {
    device('granted', {})
    expect(await pushState()).toBe('on')
    device('granted', null)
    expect(await pushState()).toBe('off')
  })
})
