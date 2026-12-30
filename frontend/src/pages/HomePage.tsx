// frontend/src/pages/HomePage.tsx
// S-12 홈 (Figma M05). 순서: 오늘 한 챌린지 → 받은 짝꿍 초대(있을 때만) → 건강 나이(높은 쪽 하나) → 오늘의 한 가지 → 오늘 할 챌린지(다음 챌린지 포함) → 식단 기록하기 → 오늘의 짝꿍 → 컨디션 → 정원 → 미니게임
//  - 화면 개선안 M05 (12/15) : 오늘 할 일(한 가지, 챌린지)을 맨 위로. 접는 "더 보기"는 12/24에 없앰 (컨디션, 미니게임도 바로 보임)
//  - 처음 보는 사람도 무엇을 하는 앱인지 알게 내 상태(건강 나이) → 오늘 할 일 → 짝꿍 → 정원과 게임 순서 (12/25 멘토링)
//  - 🔔 알림(12장)은 화면이 생기면 붙임
//  - 태블릿(768px)부터 두 줄 : 왼쪽은 오늘 할 일(한 가지, 챌린지, 식단, 컨디션), 오른쪽은 건강 나이, 짝꿍, 정원, 미니게임 (12/30 지연)
//  - 의료 안내(C-01)는 맨 아래 한 번
// 카드마다 따로 불러오고 따로 실패해서, 한 API가 안 돼도 나머지는 보임

import { useState } from 'react'
import { Link } from 'react-router-dom'
import { isPairEnabled } from '../api/pairs'
import { useAuth } from '../auth/useAuth'
import { useSeoulToday } from '../challenges/seoulToday'
import ConditionPicker from '../components/home/ConditionPicker'
import DailyActionCard from '../components/home/DailyActionCard'
import HomeGardenCard from '../components/home/HomeGardenCard'
import { useGardenWalk } from '../components/garden/useGardenWalk'
import HealthAgeCard from '../components/home/HealthAgeCard'
import PairCard from '../components/home/PairCard'
import PendingInviteCard from '../components/home/PendingInviteCard'
import TodayChallenges from '../components/home/TodayChallenges'
import MedicalNotice from '../components/common/MedicalNotice'
import { EMPTY_CHALLENGE_ACTION, homeDateLabel, homeHeadline, type TodayProgress } from '../home/homeView'
import { useIsWide } from '../layouts/useIsWide'
import { useReceivedInvites } from '../pair/useReceivedInvites'
import { MEALS_TAB } from '../records/recordTypes'
import { toRecordCard } from '../records/recordView'
import '../components/home/home.css'
import { ShieldIcon } from '../components/common/Icons'
import { CameraIcon, GameIcon } from '../components/common/UiIcons'

export default function HomePage() {
  const { state } = useAuth()
  const nickname = state.status === 'authed' ? state.me.nickname : null
  const invites = useReceivedInvites()
  const [today] = useSeoulToday() // 자정이 지나면 어제 보낸 응원이 남지 않게 짝꿍 카드를 새로 시작
  const { walk, applyCheck } = useGardenWalk()
  const [checks, setChecks] = useState(0) // 챌린지를 체크하거나 취소한 횟수 → 짝꿍 카드를 다시 불러옴

  const [progress, setProgress] = useState<TodayProgress | null>(null)
  const date = homeDateLabel(new Date())

  // 폰은 한 줄, 태블릿부터 두 줄. CSS로만 옮기면 보이는 순서와 키보드 순서가 달라져서 그리는 순서를 바꿈
  const isWide = useIsWide()
  const todo = (
    <>
      <DailyActionCard />
      <TodayChallenges onToggled={(challenge) => {
        applyCheck(challenge)
        setChecks((count) => count + 1)
      }} onProgress={setProgress} />
      <Link className="ui-btn ui-btn--secondary ui-btn--full home-meal" to={toRecordCard(MEALS_TAB.path)}>
        <span className="ui-icon-label">
          <CameraIcon />
          오늘 식단 기록하기
        </span>
      </Link>
    </>
  )
  const pair = isPairEnabled && <PairCard key={today} refreshKey={checks} hasInvite={invites.length > 0} />
  const play = (
    <>
      {state.status === 'authed' && <HomeGardenCard key={state.me.id} walk={walk} />}
      <Link className="ui-btn ui-btn--secondary ui-btn--full" to="/games">
        <span className="ui-icon-label">
          <GameIcon />
          미니게임 둘러보기
        </span>
      </Link>
    </>
  )

  return (
    <section className="home-page" aria-labelledby="home-title">
      <header className="home-header">
        {state.status === 'authed' && state.me.admin_role && (
          // 관리자만 보임 (api.md 2-5 admin_role). 막는 건 서버(14장 403)라 입구만 숨김
          <Link className="home-header__admin" to="/admin" aria-label="백오피스" title="백오피스">
            <ShieldIcon size={26} />
          </Link>
        )}
        <p className="home-header__date">{nickname ? `${nickname}님, ${date}` : date}</p>
        <h1 id="home-title" className="home-header__title">
          {homeHeadline(progress)}
        </h1>
        {/* 숫자는 제목에 있어 막대는 눈으로만 */}
        {progress && progress.total > 0 && (
          <div className="home-progress" aria-hidden="true">
            {Array.from({ length: progress.total }, (_, i) => (
              <span key={i} className={i < progress.done ? 'home-progress__on' : undefined} />
            ))}
          </div>
        )}
        {progress?.total === 0 && (
          <Link className="ui-btn ui-btn--primary ui-btn--full home-header__create" to={EMPTY_CHALLENGE_ACTION.to}>
            {EMPTY_CHALLENGE_ACTION.label}
          </Link>
        )}
      </header>
      <PendingInviteCard links={invites} />
      {isWide ? (
        <>
          <div className="home-col">
            {todo}
            <ConditionPicker />
          </div>
          <div className="home-col">
            <HealthAgeCard />
            {pair}
            {play}
          </div>
        </>
      ) : (
        <>
          <HealthAgeCard />
          {todo}
          {pair}
          <ConditionPicker />
          {play}
        </>
      )}
      {/* 추천·건강 나이가 어떤 상태든 항상 보이게 한 번 (C-01) */}
      <MedicalNotice />
    </section>
  )
}
