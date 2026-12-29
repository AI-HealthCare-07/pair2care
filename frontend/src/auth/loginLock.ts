// frontend/src/auth/loginLock.ts
// 로그인 5번 실패 잠금 (api.md 2-2). 서버가 이메일마다 잠그므로 화면도 그 이메일일 때만 막음

export interface LoginLock {
  email: string
  until: number // 풀리는 시각 (ms). 남은 초를 세지 않고 시각으로 둬야 폰이 잠들었다 깨도 맞음
}

const normalize = (email: string) => email.trim().toLowerCase() // 서버 fail_key와 같게

export const createLock = (email: string, seconds: number, now: number): LoginLock => ({ email: normalize(email), until: now + seconds * 1000 })

/** 지금 이 이메일로 다시 시도하려면 남은 초. 안 잠겼으면 0 */
export function secondsLeft(lock: LoginLock | null, email: string, now: number): number {
  if (!lock || lock.email !== normalize(email)) return 0
  return Math.max(0, Math.ceil((lock.until - now) / 1000))
}

/** 598 → "9분 58초", 45 → "45초" */
export function leftText(seconds: number): string {
  const minutes = Math.floor(seconds / 60)
  return minutes > 0 ? `${minutes}분 ${seconds % 60}초` : `${seconds}초`
}
