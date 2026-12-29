import { useEffect } from 'react'
import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { hasPickedHabit, openedEvent, sendUsage } from '../api/usage'
import Button from '../components/common/Button'
import ReconsentPage from '../pages/ReconsentPage'
import { invitePathFrom, savePendingInvite } from './pendingInvite'
import { guardRedirect } from './redirect'
import { useAuth } from './useAuth'
import './auth.css'

// 가짜 모드의 내 정보(users.ts MOCK_ME)는 설문을 끝낸 사람이라, "설문 끝낸 사람 → 예측 화면"을 그대로 두면
// 가짜 모드에서 설문 화면(S-06)을 볼 방법이 없어짐 → 가짜 모드에서만 그 이동을 건너뜀 (redirect.ts guardRedirect)
const useMock = import.meta.env.VITE_USE_MOCK === 'true'

export default function RequireAuth() {
  const { state, reload } = useAuth()
  const { pathname, search, hash } = useLocation()

  // index.html의 시작 화면과 같은 모양 (스타일도 index.html). 불러오면 바로 다음 화면으로 넘어감
  if (state.status === 'loading')
    return (
      <div className="splash" role="status">
        <img src="/icon-192.png" alt="" />
        <p>
          Pair <b>n</b> Care<span className="ui-visually-hidden"> 불러오는 중이에요.</span>
        </p>
      </div>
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
  // 약관이 바뀌었으면 설문(건강 정보)보다 먼저 물음. 주소는 그대로 둬서 동의하면 가려던 화면이 열림
  if (state.status === 'authed' && state.needsReconsent) return <ReconsentPage />
  // 로그인 안 한 사람: 로그인 뒤 다시 여기로 오도록 지금 주소를 넘김 (LoginPage가 afterLoginPath로 씀)
  // 직접 로그아웃한 경우는 그 화면(마이)으로 돌아올 이유가 없어서 안 넘김
  const redirectTo = state.status === 'guest' ? '/login' : guardRedirect(pathname, state.me.has_health_profile, useMock)
  // 초대 링크(/invite/코드, 메일은 /invite#t=토큰)에서 로그인이나 가입 설문으로 보낼 땐 그 주소를 잠깐 저장 → 가입 설문 뒤 S-09가 초대로 이어 줌 (pendingInvite.ts)
  // 로그인만 하면 from으로 바로 돌아오지만, 로그인 화면에서 "회원가입"을 누르면 from이 사라져서 (#283 현지 리뷰)
  const invitePath = redirectTo ? invitePathFrom(pathname, hash) : null
  if (invitePath) savePendingInvite(invitePath)
  if (state.status === 'guest')
    return <Navigate to="/login" replace state={state.loggedOut ? undefined : { from: pathname + search + hash }} />
  if (redirectTo) return <Navigate to={redirectTo} replace /> // 설문 안 한 사람 → 설문, 설문 끝낸 사람이 설문 화면 → 예측 화면
  return (
    <>
      <UsageTracker />
      <Outlet />
    </>
  ) // 로그인+설문 했음
}

/** 정해 둔 화면을 열면 이름만 보냄 (api.md 2-10). 재동의나 이동 중에는 그려지지 않아 세지 않음 */
function UsageTracker() {
  const { pathname, search } = useLocation()
  const event = openedEvent(pathname)
  const isHabitPicked = hasPickedHabit(pathname, search)
  useEffect(() => {
    if (event) sendUsage(event)
  }, [event])
  useEffect(() => {
    if (isHabitPicked) sendUsage('CHALLENGE_HABIT_PICKED')
  }, [isHabitPicked])
  return null
}
