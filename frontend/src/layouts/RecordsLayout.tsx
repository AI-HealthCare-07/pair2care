// frontend/src/layouts/RecordsLayout.tsx
// 기록 화면의 틀 : 위 카드와 탭 줄. 탭을 누르면 아래 내용(Outlet)만 바뀜.
// 식단만 다른 화면이라 누를 때마다 위 카드가 새로 그려져 탭 줄이 튀던 것 (12/23 지연)
//  - 제목 "내 건강 대시보드" → 지금 어때요(추이) → 무엇이 달라졌나요 → 이번 주는 이것 하나 (12/26, records/dashboardStory.ts)
//  - 그 아래 "나에게 맞춘 카드" (S-18 질환별, FocusCard) → "이번 주 설문" 카드 (S-11 진입, 7-3 weekly_survey_done) → 이번 주 챌린지 달성률 카드 (8-9·8-13, ChallengeRateCard). 탭과 상관없이 같은 카드
//  - 7-3 요약은 여기서 한 번만 불러 두 카드에 나눠 줌 (12/11 지연 님 "첫 화면은 7-3 하나로"). 탭을 바꿔도 같은 화면이라 다시 안 부름
//  - 가짜 모드: 주소 ?mock=normal|managed|activity|no_survey 로 맞춤 카드 경우 바꾸기 (api/dashboard.ts). 탭을 옮겨도 고른 경우 유지

import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Outlet, useSearchParams } from 'react-router-dom'
import { getDashboardSummary, setMockDashboardScenario, type DashboardSummary } from '../api/dashboard'
import MedicalNotice from '../components/common/MedicalNotice'
import ChallengeRateCard from '../components/record/ChallengeRateCard'
import FocusCard from '../components/record/FocusCard'
import NextStepCard from '../components/record/NextStepCard'
import WeekRecordLine from '../components/record/WeekRecordLine'
import RiskTrendCard from '../components/record/RiskTrendCard'
import RecordTabs from '../components/record/RecordTabs'
import WeeklySurveyCard from '../components/record/WeeklySurveyCard'
import '../components/record/record.css'
import { useStayOnCard } from '../navigation/useStayOnCard'
import { buildFocusCard } from '../records/focusCard'
import { topTrendDisease } from '../records/riskTrend'
import { RECORD_CARD_ID, seoulDate } from '../records/recordView'
import type { RecordsOutlet } from './recordsOutlet'
import { useIsWide } from './useIsWide'

function useSeoulDay() {
  const [today, setToday] = useState(() => seoulDate(new Date()))

  useEffect(() => {
    let timer: number
    function refresh() {
      window.clearTimeout(timer)
      const day = seoulDate(new Date())
      setToday(day)
      const nextMidnight = Date.parse(day + 'T00:00:00+09:00') + 86_400_000
      timer = window.setTimeout(refresh, Math.max(1, nextMidnight - Date.now()))
    }
    refresh()
    document.addEventListener('visibilitychange', refresh)
    return () => {
      window.clearTimeout(timer)
      document.removeEventListener('visibilitychange', refresh)
    }
  }, [])

  return today
}

export default function RecordsLayout() {
  const today = useSeoulDay()
  const [searchParams] = useSearchParams()
  const mockScenario = searchParams.get('mock')
  const [summary, setSummary] = useState<DashboardSummary | null>(null)
  const [hasFailed, setHasFailed] = useState(false)
  const pageRef = useRef<HTMLElement>(null)
  useStayOnCard(pageRef, RECORD_CARD_ID) // 챗봇 "기록 탭에서 보기"

  // 가짜 모드 경우는 layout effect로 먼저 정함. 자식(RiskTrendCard)의 effect가 부모 effect보다 먼저 돌아서,
  // 보통 effect에서 정하면 추이 카드가 바뀌기 전 경우로 불러옴 (#359 CodeRabbit)
  // 주소에 mock이 없으면(탭·기록 보기 링크로 옮김) 고른 경우를 그대로 둠
  useLayoutEffect(() => {
    if (mockScenario !== null) setMockDashboardScenario(mockScenario)
  }, [mockScenario])

  useEffect(() => {
    const controller = new AbortController()
    getDashboardSummary(controller.signal)
      .then(setSummary)
      .catch(() => {
        // 보조 카드들이라 실패하면 숨김 (WeeklySurveyCard 예전 동작과 같음)
        if (!controller.signal.aborted) setHasFailed(true)
      })
    return () => controller.abort()
  }, [mockScenario, today])

  // 주의, 높음 맞춤 카드는 위 세 칸이 같은 말을 해서 뺌. 관리 중과 낮음(이번 주 활동)은 그대로 (추이를 못 불러오면 세 칸 대신 맞춤 카드)
  const isStoryEnough = summary !== null && buildFocusCard(summary)?.kind === 'ELEVATED'
  const topTrend = summary ? topTrendDisease(summary) : hasFailed ? null : undefined

  const isWide = useIsWide()
  return (
    <main ref={pageRef} className="record-page">
      <header>
        <h1 className="record-title">내 건강 대시보드</h1>
        <p className="record-muted">기록과 관리 지수의 변화를 한눈에 봐요</p>
      </header>
      <div className="wide-grid wide-grid--side-big">
        <div className="wide-main">
          {/* key의 today : 날짜가 바뀌면 요약과 같이 추이도 다시 불러옴. 요약만 높음으로 바뀌면 맞춤 카드가 빠져 병원 안내가 안 보임 (REQ-NFR-004) */}
          {topTrend !== null && (
            <RiskTrendCard
              key={`${topTrend}-${today}`}
              disease={topTrend}
              story={{ week: topTrend && summary && <WeekRecordLine disease={topTrend} summary={summary} today={today} />, fallback: isStoryEnough && <FocusCard summary={summary} /> }}
            />
          )}
          {topTrend && <NextStepCard key={`next-${topTrend}-${today}`} disease={topTrend} />}
          {!isStoryEnough && <FocusCard summary={summary} />}
          <WeeklySurveyCard done={summary?.weekly_survey_done ?? null} />
          <ChallengeRateCard />
        </div>
        <div className="wide-side">
          <RecordTabs />
          <div className="record-body">
            <Outlet context={{ summary, today, topTrend } satisfies RecordsOutlet} />
            {!isWide && <MedicalNotice />}
          </div>
        </div>
      </div>
      {isWide && <MedicalNotice />} {/* 넓은 창에서는 두 줄에 걸쳐 맨 아래 */}
    </main>
  )
}
