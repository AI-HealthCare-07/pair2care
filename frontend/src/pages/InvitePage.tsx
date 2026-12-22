// frontend/src/pages/InvitePage.tsx
// 초대 링크를 연 사람의 화면 S-16 (Figma M17, api.md 8-3 미리보기, 8-4 수락) (12/4)
//  - 초대 메일의 링크(/invite#t=토큰)도 이 화면. 이미 회원이면 초대받은 그 계정에서만, 가입 전이었으면 링크로 가입한 계정에서 보임 (8-3b, 8-4b) (12/21)
//  - 로그인해야 들어옴. 로그인 안 했으면 로그인 뒤 이 주소로 돌아옴 (RequireAuth)
//  - 거절 버튼은 따로 없음 (8-4 : 링크를 무시하면 됨). "다음에 할게요"는 홈으로
//  - 이미 쓴 초대, 만료된 초대는 미리보기 status로 바로 알려 줌. 수락 중 서버 409, 410 문구는 그대로 보여 줌
//  - 다시 눌러도 같은 실패(내 초대 400, 404, 409, 410)면 수락 버튼을 없앰 (연타 막기, 4주차 멘토링 13번)
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { ApiError } from '../api/client'
import { clearPendingInvite, inviteTokenFromHash, readPendingInvite, savePendingInvite } from '../auth/pendingInvite'
import { acceptInvite, claimInvite, isFinalAcceptError, isPairChallengeEnabled, isPairEnabled, readInvite, type InvitePreview, type PairPartner } from '../api/pairs'
import Button from '../components/common/Button'
import TopBar from '../components/common/TopBar'
import { INDEX_NAME } from '../prediction/labels'
import '../components/pair/pair.css'

type View =
  | { kind: 'loading' }
  | { kind: 'error'; message: string; retryable: boolean }
  | { kind: 'preview'; invite: InvitePreview }
  | { kind: 'accepted'; partner: PairPartner }

const errorText = (problem: unknown, fallback: string) => (problem instanceof ApiError ? problem.message : fallback)
const monthDay = (iso: string) => new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', month: 'long', day: 'numeric' }).format(new Date(iso))

const CLOSED_TEXT: Partial<Record<InvitePreview['status'], string>> = {
  ACCEPTED: '이미 사용된 초대예요.',
  ENDED: '취소된 초대예요.',
  EXPIRED: '초대 링크가 만료됐어요. 보낸 분에게 새 링크를 받아 주세요.',
}

export default function InvitePage() {
  const { code, pairId } = useParams()
  const { hash } = useLocation()
  // 토큰이 없거나 모양이 깨진 메일 링크는 빈 값 → 서버에 묻지 않고 없는 초대로 안내
  const token = code === undefined && pairId === undefined ? (inviteTokenFromHash(hash) ?? '') : undefined
  // 코드가 바뀌면 화면 상태를 통째로 새로 시작 (앞 초대의 이름과 수락 버튼이 남지 않게, 앞 수락 결과는 버려짐, #283 CodeRabbit)
  return <Invite key={code ?? pairId ?? `#${token}`} code={code} token={token} pairId={pairId} />
}

const NOT_FOUND_TEXT = '없는 초대 링크예요. 주소를 다시 확인해 주세요.'
const EMAIL_NOT_FOUND_TEXT = '초대를 찾을 수 없어요. 초대받은 이메일로 가입한 계정인지 확인해 주세요.'

function Invite({ code, token, pairId }: { code?: string; token?: string; pairId?: string }) {
  const navigate = useNavigate()
  const received = useMemo(
    () => (code !== undefined ? { code } : pairId !== undefined ? { pairId: Number(pairId) } : { token: token ?? '' }),
    [code, token, pairId],
  )
  const openedPath = code !== undefined ? `/invite/${code}` : token ? `/invite#t=${token}` : null // 탭에 저장하는 모양 (pendingInvite.ts)
  const [view, setView] = useState<View>(token === '' ? { kind: 'error', message: NOT_FOUND_TEXT, retryable: false } : { kind: 'loading' })
  const [accepting, setAccepting] = useState(false)
  const [acceptError, setAcceptError] = useState<string | null>(null)
  const [acceptClosed, setAcceptClosed] = useState(false) // 다시 눌러도 같은 실패면 true → 버튼 없앰
  const [loadKey, setLoadKey] = useState(0) // 미리보기를 다시 부를 때 늘림
  // 수락을 기다리는 동안 화면을 떠났으면 결과로 상태를 바꾸지 않음
  const mounted = useRef(true)
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  useEffect(() => {
    if (!isPairEnabled || token === '') return
    const controller = new AbortController()
    // 지금 연 초대만 지움 : 연결된 초대(pairId)를 열었다고 탭에 있던 다른 초대까지 지우지 않게 (#568 CodeRabbit)
    const forgetPending = () => {
      if (readPendingInvite() === openedPath) clearPendingInvite()
    }
    readInvite(received, controller.signal)
      .then((invite) => {
        if (controller.signal.aborted) return
        // 초대를 봤으니 S-09의 "짝꿍 초대가 와 있어요" 카드는 더 안 띄움 (pendingInvite.ts)
        // 잠깐 못 불러온 경우엔 지우지 않음 → 다시 시도하거나 S-09에서 다시 들어올 수 있게 (#287 CodeRabbit)
        forgetPending()
        setView({ kind: 'preview', invite })
      })
      .catch((problem: unknown) => {
        if (controller.signal.aborted) return
        const notFound = problem instanceof ApiError && problem.status === 404
        if (notFound) forgetPending() // 없는 초대는 다시 열어도 같아서 지움
        setView({
          kind: 'error',
          message: notFound ? (token ? EMAIL_NOT_FOUND_TEXT : NOT_FOUND_TEXT) : errorText(problem, '초대를 불러오지 못했어요. 잠시 후 다시 시도해 주세요.'),
          retryable: !notFound,
        })
      })
    return () => controller.abort()
  }, [received, token, openedPath, loadKey])

  function retryLoad() {
    setView({ kind: 'loading' })
    setLoadKey((key) => key + 1)
  }

  async function accept() {
    if (accepting || acceptClosed) return
    setAccepting(true)
    setAcceptError(null)
    try {
      const { partner } = await acceptInvite(received)
      if (mounted.current) setView({ kind: 'accepted', partner })
    } catch (problem) {
      if (!mounted.current) return
      setAcceptError(errorText(problem, '수락하지 못했어요. 잠시 후 다시 시도해 주세요.'))
      if (isFinalAcceptError(problem)) setAcceptClosed(true)
    } finally {
      if (mounted.current) setAccepting(false)
    }
  }

  const goHome = () => navigate('/home', { replace: true })

  // 메일로 받은 초대는 내 계정에 연결해 두고 홈으로 → 홈 카드에 남아서 나중에 수락할 수 있음
  // 열기만 했을 땐 연결하지 않음 : 다른 계정으로 잘못 열면 진짜 받을 사람이 못 열게 됨
  async function later() {
    try {
      if (token) await claimInvite(token)
    } catch (problem) {
      // 잠깐 실패했으면 탭에라도 남겨서 홈 카드로 다시 열 수 있게. 못 쓰는 초대(404)는 남기지 않음
      if (openedPath && !(problem instanceof ApiError && problem.status === 404)) savePendingInvite(openedPath)
    }
    if (mounted.current) goHome() // 기다리는 동안 다른 화면으로 갔으면 끌고 오지 않음
  }

  return (
    <div className="pair-screen">
      <TopBar title="짝꿍 초대" onBack={goHome} />
      <div className="pair-screen__body">
        {!isPairEnabled ? (
          <p className="pair-muted">짝꿍 기능은 준비 중이에요. 곧 이 링크로 짝꿍이 될 수 있어요.</p>
        ) : view.kind === 'loading' ? (
          <p role="status">초대를 불러오고 있어요.</p>
        ) : view.kind === 'error' ? (
          <div className="pair-card">
            <p className="pair-alert" role="alert">
              {view.message}
            </p>
            {view.retryable && (
              <Button variant="accent" onClick={retryLoad}>
                다시 시도
              </Button>
            )}
            <Button variant="secondary" onClick={goHome}>
              홈으로 가기
            </Button>
          </div>
        ) : view.kind === 'accepted' ? (
          <div className="pair-card">
            <h1 className="pair-invite__headline" role="status">
              이제 {view.partner.nickname}님과 짝꿍이에요
            </h1>
            {/* 짝꿍 챌린지 API(8-7 PAIR)가 서버에 생기기 전엔 만들기 버튼을 숨김 */}
            {isPairChallengeEnabled && (
              <>
                <p className="pair-muted">같이 할 챌린지를 하나 만들어 볼까요? 서로 완료했는지 볼 수 있어요.</p>
                <Link className="ui-btn ui-btn--accent ui-btn--full" to={`/challenges/new?partner=${view.partner.user_id}`} replace>
                  {view.partner.nickname}님과 챌린지 만들기
                </Link>
              </>
            )}
            <Link className="ui-btn ui-btn--secondary ui-btn--full" to="/pairs" replace>
              짝꿍 탭으로
            </Link>
          </div>
        ) : CLOSED_TEXT[view.invite.status] ? (
          <div className="pair-card">
            <p className="pair-alert" role="alert">
              {CLOSED_TEXT[view.invite.status]}
            </p>
            <Button variant="secondary" onClick={goHome}>
              홈으로 가기
            </Button>
          </div>
        ) : (
          <div className="pair-card">
            <h1 className="pair-invite__headline">{view.invite.requester_nickname}님이 짝꿍 초대를 보냈어요</h1>
            <p className="pair-muted">
              짝꿍이 되면 서로의 챌린지 완료 여부만 볼 수 있어요. 건강 수치나 {INDEX_NAME}는 보이지 않아요.
            </p>
            <p className="pair-muted">{monthDay(view.invite.expires_at)}까지 수락할 수 있어요.</p>
            {acceptError && (
              <p className="pair-alert" role="alert">
                {acceptError}
              </p>
            )}
            {acceptClosed ? (
              <Button variant="secondary" fullWidth onClick={goHome}>
                홈으로 가기
              </Button>
            ) : (
              <>
                <Button variant="accent" fullWidth loading={accepting} onClick={() => void accept()}>
                  {accepting ? '수락하고 있어요' : '짝꿍 되기'}
                </Button>
                <Button variant="ghost" fullWidth disabled={accepting} onClick={() => void later()}>
                  다음에 할게요
                </Button>
              </>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
