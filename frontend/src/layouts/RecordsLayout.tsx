// frontend/src/layouts/RecordsLayout.tsx
// 기록 화면의 틀 : 위 카드와 탭 줄. 탭을 누르면 아래 내용(Outlet)만 바뀜.
// 식단만 다른 화면이라 누를 때마다 위 카드가 새로 그려져 탭 줄이 튀던 것 (12/23 지연)
//  - 맨 위 "나에게 맞춘 카드" (S-18 질환별, FocusCard) → "이번 주 설문" 카드 (S-11 진입, 7-3 weekly_survey_done) → 이번 주 챌린지 달성률 카드 (8-9·8-13, ChallengeRateCard). 탭과 상관없이 같은 카드
//  - 7-3 요약은 여기서 한 번만 불러 두 카드에 나눠 줌 (12/11 지연 님 "첫 화면은 7-3 하나로"). 탭을 바꿔도 같은 화면이라 다시 안 부름
//  - 가짜 모드: 주소 ?mock=normal|managed|activity|no_survey 로 맞춤 카드 경우 바꾸기 (api/dashboard.ts). 탭을 옮겨도 고른 경우 유지

import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from 'react'
import { NavigationType, Outlet, useLocation, useNavigationType, useSearchParams } from 'react-router-dom'
import { getDashboardSummary, setMockDashboardScenario, type DashboardSummary } from '../api/dashboard'
import MedicalNotice from '../components/common/MedicalNotice'
import ChallengeRateCard from '../components/record/ChallengeRateCard'
import FocusCard from '../components/record/FocusCard'
import RecordTabs from '../components/record/RecordTabs'
import WeeklySurveyCard from '../components/record/WeeklySurveyCard'
import '../components/record/record.css'
import { RECORD_CARD_ID, seoulDate } from '../records/recordView'
import type { RecordsOutlet } from './recordsOutlet'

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
  const pageRef = useRef<HTMLElement>(null)
  useStayOnRecordCard(pageRef)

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
      })
    return () => controller.abort()
  }, [mockScenario, today])

  return (
    <main ref={pageRef} className="record-page">
      <h1 className="ui-visually-hidden">기록</h1>
      <FocusCard summary={summary} />
      <WeeklySurveyCard done={summary?.weekly_survey_done ?? null} />
      <ChallengeRateCard />
      <RecordTabs />
      <div className="record-body">
        <Outlet context={{ summary, today } satisfies RecordsOutlet} />
        <MedicalNotice />
      </div>
    </main>
  )
}

const STAY_MS = 3000 // 위 카드들이 다 불려 올 만큼만. 그 뒤엔 화면을 건드리지 않음

/** #record-card로 들어오면(챗봇 "기록 탭에서 보기") 위 카드들이 늦게 떠도 기록 카드에 머무름 (12/21 QA 31번).
 *  ScrollRestoration은 처음 한 번만 내려가는데, 그때는 화면이 짧아 못 내려가고 뒤에 뜬 카드들이 기록 카드를 밀어냄 */
function useStayOnRecordCard(pageRef: RefObject<HTMLElement | null>) {
  const { hash, key } = useLocation()
  const isBack = useNavigationType() === NavigationType.Pop // 뒤로 가기는 보던 위치 그대로
  useEffect(() => {
    const page = pageRef.current
    if (!page || isBack || hash !== `#${RECORD_CARD_ID}`) return
    const observer = new ResizeObserver(() => document.getElementById(RECORD_CARD_ID)?.scrollIntoView())
    observer.observe(page)
    const stop = () => observer.disconnect() // 사용자가 직접 움직이면 바로 멈춤
    const timer = setTimeout(stop, STAY_MS)
    const events = ['wheel', 'touchstart', 'pointerdown', 'keydown'] as const
    events.forEach((name) => window.addEventListener(name, stop, { passive: true }))
    return () => {
      stop()
      clearTimeout(timer)
      events.forEach((name) => window.removeEventListener(name, stop))
    }
  }, [pageRef, hash, key, isBack])
}
