// frontend/src/pages/HomePage.tsx
// S-12 홈 (Figma M05). 순서: 오늘 한 챌린지 → 정원 → 오늘의 짝꿍 → 오늘의 한 가지 → 받은 짝꿍 초대(있을 때만) → 오늘 할 챌린지(다음 챌린지 포함) → 식단 기록하기 → 건강 나이(높은 쪽 하나) → 더 보기(컨디션, 미니게임)
//  - 화면 개선안 M05 (12/15) : 오늘 할 일(한 가지, 챌린지)을 맨 위로, 보조는 "더 보기"로 접음
//    식단 기록하기는 더 보기 밖으로 (12/15 멘토링 : 매일 할 일인데 접혀 있으면 안 누름)
//    건강 나이는 접지 않음 : 혈압 180/120 이상이면 이 카드에 빨간 안내 줄이 함께 나와서 숨기면 안 됨
//  - 건강 나이는 Figma M05에 자리가 없어서 11/25 팀장님 순서로 넣음, 컨디션은 12/15부터 더 보기 안
//  - 🔔 알림(12장)은 화면이 생기면 붙임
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
import HealthAgeCard from '../components/home/HealthAgeCard'
import PairCard from '../components/home/PairCard'
import PendingInviteCard from '../components/home/PendingInviteCard'
import TodayChallenges from '../components/home/TodayChallenges'
import MedicalNotice from '../components/common/MedicalNotice'
import { EMPTY_CHALLENGE_ACTION, homeDateLabel, homeHeadline, type TodayProgress } from '../home/homeView'
import { useReceivedInvites } from '../pair/useReceivedInvites'
import '../components/home/home.css'
import { ShieldIcon } from '../components/common/Icons'
import { CameraIcon, GameIcon } from '../components/common/UiIcons'

export default function HomePage() {
  const { state } = useAuth()
  const nickname = state.status === 'authed' ? state.me.nickname : null
  const invites = useReceivedInvites()
  const [today] = useSeoulToday() // 자정이 지나면 어제 보낸 응원이 남지 않게 짝꿍 카드를 새로 시작
  const [checks, setChecks] = useState(0) // 챌린지를 체크하거나 취소한 횟수 → 짝꿍 카드를 다시 불러옴

  const [progress, setProgress] = useState<TodayProgress | null>(null)
  const date = homeDateLabel(new Date())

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
      {state.status === 'authed' && <HomeGardenCard key={state.me.id} userId={state.me.id} refreshKey={checks} />}
      {isPairEnabled && <PairCard key={today} refreshKey={checks} hasInvite={invites.length > 0} />}
      <DailyActionCard />
      <PendingInviteCard links={invites} />
      <TodayChallenges onToggled={() => setChecks((count) => count + 1)} onProgress={setProgress} />
      <Link className="ui-btn ui-btn--secondary ui-btn--full home-meal" to="/records/meals">
        <span className="ui-icon-label">
          <CameraIcon />
          오늘 식단 기록하기
        </span>
      </Link>
      <HealthAgeCard />
      <details className="home-more">
        <summary>더 보기 (컨디션, 미니게임)</summary>
        <div className="home-more__body">
          <ConditionPicker />
          <Link className="ui-btn ui-btn--secondary ui-btn--full" to="/games">
            <span className="ui-icon-label">
              <GameIcon />
              미니게임 둘러보기
            </span>
          </Link>
        </div>
      </details>
      {/* 추천·건강 나이가 어떤 상태든 항상 보이게 한 번 (C-01) */}
      <MedicalNotice />
    </section>
  )
}
