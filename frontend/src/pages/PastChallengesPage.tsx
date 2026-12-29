// frontend/src/pages/PastChallengesPage.tsx
// 지난 챌린지 모두 보기 (S-13에서 "지난 챌린지 모두 보기"로 들어옴, 12/11 지연)
//  - 8-9 view=PAST 전체, 실제로 끝난 날 늦은 것 먼저 (서버 정렬). 한 줄 모양은 목록과 같음 (PastChallengeRow)
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { listPastChallenges, type PastChallenge } from '../api/challenges'
import { ApiError } from '../api/client'
import TopBar from '../components/common/TopBar'
import PastChallengeRow from '../components/challenge/PastChallengeRow'
import { hasPreviousEntry } from '../navigation/historyState'
import '../components/challenge/challenge.css'
import Skeleton from '../components/common/Skeleton'

type View = { kind: 'loading' } | { kind: 'error'; message: string } | { kind: 'ready'; items: PastChallenge[] }

export default function PastChallengesPage() {
  const navigate = useNavigate()
  const [view, setView] = useState<View>({ kind: 'loading' })
  const back = () => (hasPreviousEntry(window.history.state) ? navigate(-1) : navigate('/challenges'))

  useEffect(() => {
    const controller = new AbortController()
    listPastChallenges(controller.signal)
      .then((items) => {
        if (!controller.signal.aborted) setView({ kind: 'ready', items })
      })
      .catch((problem: unknown) => {
        if (controller.signal.aborted) return
        setView({ kind: 'error', message: problem instanceof ApiError ? problem.message : '지난 챌린지를 불러오지 못했어요. 잠시 후 다시 시도해 주세요.' })
      })
    return () => controller.abort()
  }, [])

  return (
    <div className="challenge-detail">
      <TopBar title="지난 챌린지" onBack={back} />
      <section className="challenge-page" aria-label="지난 챌린지 목록">
        {view.kind === 'loading' && <Skeleton card label="지난 챌린지를 불러오고 있어요." lines={[55, 40]} />}
        {view.kind === 'error' && (
          <p className="challenge-alert" role="alert">
            {view.message}
          </p>
        )}
        {view.kind === 'ready' && view.items.length === 0 && <p className="challenge-muted">아직 끝난 챌린지가 없어요.</p>}
        {view.kind === 'ready' && view.items.length > 0 && (
          <ul className="challenge-list">
            {view.items.map((item) => (
              <li key={item.id}>
                <PastChallengeRow item={item} />
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}
