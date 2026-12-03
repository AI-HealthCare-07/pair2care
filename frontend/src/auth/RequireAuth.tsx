import { Navigate, Outlet, useLocation } from 'react-router-dom'
import Button from '../components/common/Button'
import { guardRedirect } from './redirect'
import { useAuth } from './useAuth'
import './auth.css'

// 가짜 모드의 내 정보(users.ts MOCK_ME)는 설문을 끝낸 사람이라, "설문 끝낸 사람 → 예측 화면"을 그대로 두면
// 가짜 모드에서 설문 화면(S-06)을 볼 방법이 없어짐 → 가짜 모드에서만 그 이동을 건너뜀 (redirect.ts guardRedirect)
const useMock = import.meta.env.VITE_USE_MOCK === 'true'

export default function RequireAuth() {
  const { state, reload } = useAuth()
  const { pathname, search } = useLocation()

  if (state.status === 'loading')
    return (
      <p className="auth-status" role="status">
        불러오는 중이에요.
      </p>
    )
  if (state.status === 'error')
    return (
      <div className="auth-status" role="alert">
        <p>내 정보를 불러오지 못했어요.</p>
        <Button variant="secondary" onClick={() => void reload()}>
          다시 시도
        </Button>
      </div>
    )
  // 로그인 안 한 사람: 로그인 뒤 다시 여기로 오도록 지금 주소를 넘김 (LoginPage가 afterLoginPath로 씀)
  // 직접 로그아웃한 경우는 그 화면(마이)으로 돌아올 이유가 없어서 안 넘김
  if (state.status === 'guest')
    return <Navigate to="/login" replace state={state.loggedOut ? undefined : { from: pathname + search }} />
  const redirectTo = guardRedirect(pathname, state.me.has_health_profile, useMock)
  if (redirectTo) return <Navigate to={redirectTo} replace /> // 설문 안 한 사람 → 설문, 설문 끝낸 사람이 설문 화면 → 예측 화면
  return <Outlet /> // 로그인+설문 했음
}
