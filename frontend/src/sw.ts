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

// 웹 푸시(push, notificationclick)는 S4에서 여기에 추가
