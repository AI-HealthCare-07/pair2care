// frontend/src/components/home/PairCard.tsx
// 홈 인사말 아래 "오늘의 짝꿍" (api.md 8-5c, 12/22 멘토링 : 홈에서 짝꿍이 보이고 할 수 있는 것이 있게)
//  - 어떤 상황인지는 서버가 정하고, 여기서는 글과 버튼만 고름. 재촉하는 말("아직 안 했어요")은 쓰지 않음
//  - 처음에 못 불러오면 카드를 숨기고, 다시 부르다 실패하면 보던 카드를 그대로 둠
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { readPairToday, type PairToday } from '../../api/pairToday'
import Skeleton from '../common/Skeleton'
import CheerBox from '../pair/CheerBox'

/** refreshKey : 홈에서 챌린지를 체크하거나 취소하면 늘어남. 날짜가 바뀌면 부르는 쪽이 key로 새로 시작 */
export default function PairCard({ refreshKey, hasInvite }: { refreshKey: number; hasInvite: boolean }) {
  const [today, setToday] = useState<PairToday | 'loading' | null>('loading')

  useEffect(() => {
    let controller = new AbortController()
    const load = () => {
      controller.abort()
      controller = new AbortController()
      const { signal } = controller
      readPairToday(signal).then(
        (value) => {
          if (!signal.aborted) setToday(value)
        },
        () => {
          if (!signal.aborted) setToday((current) => (current === 'loading' ? null : current))
        },
      )
    }
    // 폰에서 앱으로 돌아오면 그사이 짝꿍이 한 것과 보낸 응원이 보이게
    const onVisible = () => {
      if (document.visibilityState === 'visible') load()
    }
    load()
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      controller.abort()
      document.removeEventListener('visibilitychange', onVisible)
    }
  }, [refreshKey])

  // 보낸 챌린지의 카드일 때만 (기다리는 동안 다른 챌린지로 바뀌었을 수 있음)
  const onSent = (challengeId: number, message: string) =>
    setToday((current) => (current && current !== 'loading' && current.challenge?.id === challengeId ? { ...current, sent_cheer: message } : current))

  return <PairCardView today={today} hasInvite={hasInvite} onSent={onSent} />
}

interface ViewProps {
  today: PairToday | 'loading' | null
  hasInvite: boolean // 받은 짝꿍 초대 카드가 따로 보이는지
  onSent: (challengeId: number, message: string) => void
}

export function PairCardView({ today, hasInvite, onSent }: ViewProps) {
  if (today === 'loading') return <Skeleton card label="짝꿍 소식을 불러오고 있어요." lines={[35, 70]} />
  if (!today || (today.state === 'NO_PAIR' && hasInvite)) return null
  const { partner, challenge } = today
  const { headline, action } = cardText(today)
  return (
    <section className="home-card home-pair" aria-labelledby="home-pair-title">
      <h2 id="home-pair-title" className="home-card__eyebrow">
        오늘의 짝꿍
      </h2>
      <div className={partner ? 'home-pair__head' : undefined}>
        {partner && (
          <span className="pair-avatar" aria-hidden="true">
            {[...partner.nickname][0]}
          </span>
        )}
        <div>
          <strong className="home-pair__headline">{headline}</strong>
          {challenge && (
            <p className="home-muted">
              {challenge.title}
              {challenge.filled !== null && <span className="home-pair__count">이번 주 함께 {challenge.filled}/{challenge.total}칸</span>}
            </p>
          )}
        </div>
      </div>
      {today.state === 'TOGETHER' && partner && challenge && (
        <CheerBox key={challenge.id} challengeId={challenge.id} nickname={partner.nickname} cheers={today} onSent={(message) => onSent(challenge.id, message)} />
      )}
      {action && (
        <Link className="ui-btn ui-btn--accent ui-btn--full" to={action.to}>
          {action.label}
        </Link>
      )}
    </section>
  )
}

/** 상황별 글과 버튼 (설계 12/22). 응원 버튼은 CheerBox */
function cardText({ state, partner, challenge, i_checked_today, partner_checked_today }: PairToday): { headline: string; action?: { label: string; to: string } } {
  const who = `${partner?.nickname}님`
  const detail = `/challenges/${challenge?.id}`
  switch (state) {
    case 'INVITED':
      return { headline: `${who}이 같이 하재요`, action: { label: '보러 가기', to: detail } }
    case 'TOGETHER':
      if (i_checked_today && partner_checked_today) return { headline: '오늘 둘 다 해냈어요!', action: { label: '함께 채운 칸 보기', to: detail } }
      return { headline: partner_checked_today ? `${who}이 오늘 해냈어요` : `${who}과 같이 힘내 볼까요?` }
    case 'WAITING':
      return { headline: `${who}의 답을 기다리고 있어요`, action: { label: '챌린지 보기', to: detail } }
    case 'NO_CHALLENGE':
      return { headline: `${who}과 짝꿍이에요`, action: { label: '같이 챌린지 만들기', to: `/challenges/new?partner=${partner?.user_id}` } }
    case 'NO_PAIR':
      return { headline: '같이 하면 꾸준히 하기 쉬워요', action: { label: '짝꿍 초대하기', to: '/pairs' } }
  }
}
