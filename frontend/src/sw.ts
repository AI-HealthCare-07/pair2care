/// <reference lib="webworker" />
import { cleanupOutdatedCaches, precacheAndRoute } from 'workbox-precaching'

declare const self: ServiceWorkerGlobalScope

// 새 버전이 깔리면 기다리지 않고 바로 켜고, 열려 있는 화면도 새 워커가 맡음 (12/18 성은 : 배포 뒤 옛 화면이 남아 약관 보기가 안 열림)
// injectManifest라 vite.config의 autoUpdate만으론 안 켜져서 여기서 직접 부름
self.skipWaiting()
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()))

// 예전 버전이 남긴 캐시를 지움
cleanupOutdatedCaches()
// 빌드 때 vite-plugin-pwa가 캐시할 파일 목록을 여기에 넣어 줌
precacheAndRoute(self.__WB_MANIFEST)

interface PushPayload {
  title: string
  body?: string | null
  url?: string // 누르면 열 화면 (같은 사이트 경로만)
}

// 서버가 보낸 웹 푸시를 알림으로 띄움 (api.md 12-5). 내용이 깨졌으면 기본 문구로라도 띄움 (사파리는 안 띄우면 구독을 끊음)
self.addEventListener('push', (event) => {
  let payload: PushPayload = { title: 'Pair n Care', body: '새 소식이 있어요.' }
  try {
    payload = { ...payload, ...(event.data?.json() as PushPayload) }
  } catch {
    // JSON이 아니면 기본 문구
  }
  event.waitUntil(
    self.registration.showNotification(payload.title, {
      body: payload.body ?? undefined,
      icon: '/icon-192.png',
      data: { url: payload.url },
    }),
  )
})

// 알림을 누르면 열린 창이 있으면 그 창에서, 없으면 새 창으로 해당 화면을 엶
self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const raw = (event.notification.data as { url?: string } | null)?.url
  const url = raw && raw.startsWith('/') && !raw.startsWith('//') ? raw : '/' // 다른 사이트로는 안 보냄
  event.waitUntil(
    (async () => {
      const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
      const client = windows[0]
      try {
        if (client) {
          await client.focus()
          await client.navigate(url) // 서비스 워커가 아직 잡지 않은 창이면 실패 → 새 창으로
          return
        }
      } catch {
        // 아래에서 새 창
      }
      await self.clients.openWindow(url)
    })(),
  )
})
