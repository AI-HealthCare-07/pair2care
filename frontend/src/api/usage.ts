// frontend/src/api/usage.ts
// 2-10 이용 기록 : 어느 화면까지 갔는지 이름만 보냄. 선택 동의를 켠 회원만 서버가 저장함
import { apiFetch } from './client'

const useMock = import.meta.env.VITE_USE_MOCK === 'true'

/** 화면이 세는 행동. 만들기, 질문, 설문 완료는 서버가 직접 셈 */
export type UsageEvent =
  | 'CHALLENGE_TAB_OPENED'
  | 'CHALLENGE_OPENED'
  | 'CHALLENGE_HABIT_PICKED'
  | 'CHAT_OPENED'
  | 'SURVEY_OPENED'

const EVENT_BY_PATH: Record<string, UsageEvent> = {
  '/challenges': 'CHALLENGE_TAB_OPENED',
  '/challenges/new': 'CHALLENGE_OPENED',
  '/chat': 'CHAT_OPENED',
  '/onboarding': 'SURVEY_OPENED',
}

export const openedEvent = (pathname: string): UsageEvent | null => EVENT_BY_PATH[pathname.replace(/\/+$/, '')] ?? null

/** 챌린지 만들기에서 습관을 골라 다음 단계(?template=)로 간 것. 어떤 습관인지는 보내지 않음 */
export const hasPickedHabit = (pathname: string, search: string) =>
  openedEvent(pathname) === 'CHALLENGE_OPENED' && new URLSearchParams(search).has('template')

/** 실패해도 화면에는 알리지 않음 (숫자 하나가 빠질 뿐) */
export function sendUsage(step: UsageEvent): void {
  if (useMock) return
  apiFetch('/usage-events', { method: 'POST', body: JSON.stringify({ step }) }).catch(() => undefined)
}
