// frontend/src/auth/useLogout.ts
// 이 기기에서 로그아웃 (마이, 재동의 화면이 같이 씀)

import { useState } from 'react'
import { logout } from '../api/auth'
import { currentSubscription } from '../notifications/push'
import { clearSentInvites } from '../pair/sentInvites'
import { useAuth } from './useAuth'

export function useLogout() {
  const { clear } = useAuth()
  const [loggingOut, setLoggingOut] = useState(false)

  async function handleLogout() {
    setLoggingOut(true)
    // 로그아웃하면 이 기기로 알림이 안 가게 구독도 끊음 (2-4). 다음 사람이 이 기기로 로그인해도 앞 사람 알림이 안 옴
    const subscription = await currentSubscription().catch(() => null)
    try {
      await logout(subscription?.endpoint) // 서버가 refresh 쿠키와 이 기기 구독을 지움 (2-4, 로그인 없이도 204)
    } catch {
      // 서버가 안 받아도 이 기기에서는 로그아웃 (메모리 토큰은 logout()이 비움)
    } finally {
      await subscription?.unsubscribe().catch(() => false)
      clearSentInvites() // 이 기기에 적어 둔 초대 받는 사람 이메일
      clear() // 가드가 /login으로 보냄 (직접 로그아웃이라 "로그인 뒤 돌아올 주소"는 안 붙음)
    }
  }

  return { loggingOut, handleLogout }
}
