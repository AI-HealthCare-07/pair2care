// frontend/src/notifications/homeScreen.ts
// 아이폰·아이패드는 홈 화면에 추가한 앱에서만 웹 푸시를 받음 (iOS 16.4+, REQ-NOTI-003) → 그 경우에만 C-03 안내를 띄움

/** iOS 기기인데 아직 홈 화면 앱으로 열지 않았으면 true */
export function needsHomeScreenForPush(userAgent: string, maxTouchPoints: number, isStandalone: boolean): boolean {
  if (isStandalone) return false
  if (/iPhone|iPad|iPod/.test(userAgent)) return true
  return /Macintosh/.test(userAgent) && maxTouchPoints > 1 // iPadOS 13+는 맥으로 보고함, 터치로 구분
}

/** 지금 브라우저에서 판정 (화면에서 부름) */
export function needsHomeScreenHere(): boolean {
  const isStandalone =
    (navigator as Navigator & { standalone?: boolean }).standalone === true ||
    window.matchMedia('(display-mode: standalone)').matches
  return needsHomeScreenForPush(navigator.userAgent, navigator.maxTouchPoints, isStandalone)
}
