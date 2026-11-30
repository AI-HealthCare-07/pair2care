// frontend/src/notifications/homeScreen.ts
// 아이폰·아이패드는 홈 화면에 추가한 앱에서만 웹 푸시를 받음 (iOS 16.4+, REQ-NOTI-003) → 그 경우에만 C-03 안내를 띄움

/** iOS 기기인데 아직 홈 화면 앱으로 열지 않았으면 true */
export function needsHomeScreenForPush(userAgent: string, maxTouchPoints: number, isStandalone: boolean): boolean {
  if (isStandalone) return false
  if (/iPhone|iPad|iPod/.test(userAgent)) return true
  return /Macintosh/.test(userAgent) && maxTouchPoints > 1 // iPadOS 13+는 맥으로 보고함, 터치로 구분
}

/**
 * 사파리가 아니면(카톡·인스타·네이버 앱 안 브라우저, iOS 크롬·파이어폭스·엣지) "홈 화면에 추가"가 없거나 다른 데 있어서
 * 안내 첫 단계를 "사파리로 열기"로 바꿈 (#184 현지 리뷰)
 */
export function needsSafariFirst(userAgent: string): boolean {
  return /KAKAOTALK|NAVER\(inapp|Instagram|FBAN|FBAV|Line\/|CriOS|FxiOS|EdgiOS/.test(userAgent)
}

/** 지금 브라우저에서 판정 (화면에서 부름) */
export function needsHomeScreenHere(): boolean {
  const isStandalone =
    (navigator as Navigator & { standalone?: boolean }).standalone === true ||
    window.matchMedia('(display-mode: standalone)').matches
  return needsHomeScreenForPush(navigator.userAgent, navigator.maxTouchPoints, isStandalone)
}
