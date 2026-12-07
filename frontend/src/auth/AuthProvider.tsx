import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { fetchMe } from '../api/users'
import { ApiError, onSessionExpired } from '../api/client'
import { AuthContext, type AuthState } from './authContext'
import { clearPendingInvite } from './pendingInvite'

async function loadState(): Promise<AuthState> {
  try {
    return { status: 'authed', me: await fetchMe() }
  } catch (err) {
    if (err instanceof ApiError && err.status === 401) return { status: 'guest' }
    return { status: 'error' }
  }
}

export default function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>({ status: 'loading' })

  const reload = useCallback(async () => {
    setState(await loadState())
  }, [])

  // 로그아웃과 세션 만료 둘 다 받아 둔 초대 코드를 지움: 같은 탭에서 다른 계정으로 들어오면 앞 사람의
  // 초대 카드가 S-09에 보이고, 그 사람이 남의 초대를 수락할 수 있어서 (#287 지연 님, CodeRabbit)
  // 같은 사람이 다시 로그인하면 카드는 없지만 받은 초대 링크를 다시 열면 됨
  const clear = useCallback(() => {
    clearPendingInvite()
    setState({ status: 'guest', loggedOut: true })
  }, [])

  // 세션 만료(refresh 실패) → guest. loggedOut이 아니라서 가드가 보던 화면을 from에 담아 로그인 뒤 돌려보냄
  useEffect(() => {
    onSessionExpired(() => {
      clearPendingInvite()
      setState((prev) => (prev.status === 'guest' ? prev : { status: 'guest' }))
    })
    return () => onSessionExpired(null)
  }, [])

  useEffect(() => {
    let ignore = false
    loadState().then((next) => {
      if (!ignore) setState(next)          // 화면이 이미 사라졌으면 무시 (StrictMode에서 두 번 돌아도 안전)
    })
    return () => { ignore = true }
  }, [])

  const value = useMemo(() => ({ state, reload, clear }), [state, reload, clear])
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}