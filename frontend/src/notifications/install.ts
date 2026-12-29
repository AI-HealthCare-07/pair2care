// frontend/src/notifications/install.ts
// 안드로이드·PC 크롬의 "앱 설치" (beforeinstallprompt). 크롬이 설치 조건이 되면 이벤트를 한 번 주는데,
// 화면이 뜨기 전에 올 수 있어서 앱 시작 때 받아 두고, 마이의 설치 버튼이 꺼내 씀. https·localhost에서만 옴 (아이폰은 없음 → C-03 안내)

interface BeforeInstallPromptEvent extends Event {
  prompt(): Promise<void>
  userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }>
}

let deferred: BeforeInstallPromptEvent | null = null
const listeners = new Set<() => void>()
const notify = () => listeners.forEach((listener) => listener())

/** main.tsx에서 한 번 부름 */
export function listenForInstallPrompt(): void {
  window.addEventListener('beforeinstallprompt', (event) => {
    event.preventDefault() // 크롬 기본 설치 띠 대신 우리 버튼으로
    deferred = event as BeforeInstallPromptEvent
    notify()
  })
  window.addEventListener('appinstalled', () => {
    deferred = null
    notify()
  })
}

/** useSyncExternalStore용 */
export function subscribeInstall(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export const canInstall = (): boolean => deferred !== null

/** 설치 창 띄우기. 이벤트는 한 번만 쓸 수 있어서 바로 비움 (거절하면 크롬이 나중에 다시 줄 때까지 버튼 숨김) */
export async function promptInstall(): Promise<void> {
  const event = deferred
  if (!event) return
  deferred = null
  notify()
  try {
    await event.prompt()
    await event.userChoice
  } catch {
    // 크롬이 설치 창을 못 띄움(이미 설치 중 등) → 조용히 무시, 다음 이벤트 때 버튼이 다시 생김 (#184 리뷰)
  }
}
