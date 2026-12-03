// frontend/src/pages/ChallengesPage.tsx
// S-13 챌린지 목록 (Figma M21, api.md 8-9). 진행 중인 내 챌린지 + 만들기 버튼 (12/3)
//  - 줄을 누르면 상세(S-15)로. 오늘 체크는 홈과 상세에서 함
//  - 짝꿍 API(8-2~8-6) 전이라 짝꿍 이름, 계속할지 고르기(decision_required)는 아직 안 보여 줌
import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { listChallenges, type Challenge } from '../api/challenges'
import { ApiError } from '../api/client'
import ChallengeRow from '../components/common/ChallengeRow'
import { ChallengeIcon } from '../components/common/NavIcons'
import '../components/challenge/challenge.css'
import { challengeSubText } from '../challenges/challengeForm'

type View = { kind: 'loading' } | { kind: 'error'; message: string } | { kind: 'ready'; items: Challenge[] }

export default function ChallengesPage() {
  const navigate = useNavigate()
  const [view, setView] = useState<View>({ kind: 'loading' })

  useEffect(() => {
    const controller = new AbortController()
    listChallenges(controller.signal)
      .then((items) => {
        if (!controller.signal.aborted) setView({ kind: 'ready', items })
      })
      .catch((problem: unknown) => {
        if (controller.signal.aborted) return
        const message = problem instanceof ApiError ? problem.message : '챌린지를 불러오지 못했어요. 잠시 후 다시 시도해 주세요.'
        setView({ kind: 'error', message })
      })
    return () => controller.abort()
  }, [])

  const createLink = (
    <Link className="ui-btn ui-btn--primary ui-btn--full" to="/challenges/new">
      새 챌린지 만들기
    </Link>
  )

  return (
    <section className="challenge-page" aria-labelledby="challenge-title">
      <h1 id="challenge-title">챌린지</h1>
      {view.kind === 'loading' && <p role="status">챌린지를 불러오고 있어요.</p>}
      {view.kind === 'error' && (
        <p className="challenge-alert" role="alert">
          {view.message}
        </p>
      )}
      {view.kind === 'ready' && view.items.length === 0 && (
        <div className="challenge-empty">
          <span className="habit-badge" aria-hidden="true">
            <ChallengeIcon />
          </span>
          <p>
            <strong>아직 진행 중인 챌린지가 없어요</strong>
          </p>
          <p className="challenge-muted">작은 습관 하나부터 시작해 볼까요?</p>
          {createLink}
        </div>
      )}
      {view.kind === 'ready' && view.items.length > 0 && (
        <>
          {createLink}
          <p className="challenge-muted">진행 중 {view.items.length}개</p>
          <ul className="challenge-list">
            {view.items.map((challenge) => (
              <li key={challenge.id}>
                <ChallengeRow
                  title={challenge.title}
                  sub={challengeSubText(challenge)}
                  meta={`${challenge.this_week.checked}/${challenge.this_week.target}`}
                  checked={challenge.checked_today}
                  onOpen={() => navigate(`/challenges/${challenge.id}`)}
                />
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  )
}
