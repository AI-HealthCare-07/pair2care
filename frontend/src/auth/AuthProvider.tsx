import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { readNeedsReconsent } from '../api/consents'
import { fetchMe } from '../api/users'
import { ApiError, getAuthGeneration, onSessionExpired } from '../api/client'
import { AuthContext, type AuthState } from './authContext'
import { clearPendingInvite } from './pendingInvite'

async function loadState(): Promise<AuthState> {
  try {
    // 재동의 확인이 안 되면 막지 않고 들여보냄. 다음에 앱을 열 때 다시 확인함
    const [me, needsReconsent] = await Promise.all([fetchMe(), readNeedsReconsent().catch(() => false)])
    return { status: 'authed', me, needsReconsent }
  } catch (err) {
    if (err instanceof ApiError && err.status === 401) return { status: 'guest' }
    return { status: 'error' }
  }
}

export default function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>({ status: 'loading' })

  // 불러오는 사이 로그인, 로그아웃, 다른 탭 계정 변경이 있었으면 옛 결과로 덮지 않음 (CodeRabbit #365)
  const reload = useCallback(async () => {
    const generation = getAuthGeneration()
    const next = await loadState()
    if (generation === getAuthGeneration()) setState(next)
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
      setState((prev) => {
        // 로그인했던 사람의 세션이 끝났을 때만 지움. 처음 앱을 열 때(로그인 전) 불리는 경우엔 초대 링크로
        // 받아 둔 코드를 남겨야 가입, 설문 뒤 S-09 카드가 뜸 (가입 화면 새로고침, #287 CodeRabbit)
        if (prev.status === 'authed') clearPendingInvite()
        return prev.status === 'guest' ? prev : { status: 'guest' }
      })
    })
    return () => onSessionExpired(null)
  }, [])

  useEffect(() => {
    let ignore = false
    const generation = getAuthGeneration()
    loadState().then((next) => {
      if (!ignore && generation === getAuthGeneration()) setState(next)          // 화면이 이미 사라졌으면 무시 (StrictMode에서 두 번 돌아도 안전)
    })
    return () => { ignore = true }
  }, [])

  const value = useMemo(() => ({ state, reload, clear }), [state, reload, clear])
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}