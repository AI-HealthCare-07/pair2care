// frontend/src/pages/RecordsPage.tsx
// S-19 기록 탭 (Figma M07) · REQ-DASH-001·002 · api.md 6-2
//  - 주소 /records/<kind> (kind: blood-pressure · blood-glucose · weight · steps · exercise · alcohol), /records만 오면 혈압으로
//  - 식단 탭은 현지 님 MealsPage(/records/meals)로 이동 (RecordTabs가 같은 탭 줄을 그림)
//  - 카드: 최근 2주 그래프(7-2 하루 평균, 가로는 날짜) + 최근 기록 목록(6-2 원래 값) + [+ 오늘 ○○ 기록하기] → 입력 화면(M07-c)
//  - 혈압 탭엔 고혈압, 혈당 탭엔 당뇨 위험도 추이 카드 (7-1, RiskTrendCard)
//  - 맨 위 "나에게 맞춘 카드" (S-18 질환별, FocusCard) → "이번 주 설문" 카드 (S-11 진입, 7-3 weekly_survey_done) → 이번 주 챌린지 달성률 카드 (8-9·8-13, ChallengeRateCard). 탭과 상관없이 같은 카드
//  - 7-3 요약은 여기서 한 번만 불러 두 카드에 나눠 줌 (12/11 지연 님 "첫 화면은 7-3 하나로"). 탭을 바꿔도 같은 화면이라 다시 안 부름
//  - 가짜 모드: 주소 ?mock=normal|managed|activity|no_survey 로 맞춤 카드 경우 바꾸기 (api/dashboard.ts). 탭을 옮겨도 고른 경우 유지

import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from 'react'
import { Link, Navigate, NavigationType, useLocation, useNavigationType, useParams, useSearchParams } from 'react-router-dom'
import { isChatEnabled } from '../api/chat'
import { ApiError } from '../api/client'
import { getDailyPoints, getDashboardSummary, setMockDashboardScenario, type DashboardSummary, type DayPoint, type SummaryLog } from '../api/dashboard'
import { listHealthLogs, type HealthLog } from '../api/healthLogs'
import MedicalNotice from '../components/common/MedicalNotice'
import ChallengeRateCard from '../components/record/ChallengeRateCard'
import FocusCard from '../components/record/FocusCard'
import RecordChart from '../components/record/RecordChart'
import RecordTabs from '../components/record/RecordTabs'
import RiskTrendCard from '../components/record/RiskTrendCard'
import WeeklySurveyCard from '../components/record/WeeklySurveyCard'
import '../components/record/record.css'
import { DEFAULT_RECORD_KIND, formatLogValue, isUnusualValue, recordTypeOf, type RecordType } from '../records/recordTypes'
import { averageText, compareQuestion, ROUND_TYPES, weekCells } from '../records/weekSummary'
import { TODAY } from '../records/labels'
import { dayPosition, isTodayKst, logTimeLabel, RECORD_CARD_ID, recentRange, seoulDate, unusualLogsByDay } from '../records/recordView'
import Skeleton from '../components/common/Skeleton'

const LIST_LIMIT = 7 // 목록엔 최근 7개만 (그래프는 2주 전부)

type Load = { logs: HealthLog[]; days: DayPoint[]; from: string } | { error: string }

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

export default function RecordsPage() {
  const today = useSeoulDay()
  const { kind } = useParams()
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

  const type = recordTypeOf(kind)
  if (!type) return <Navigate to={`/records/${DEFAULT_RECORD_KIND}`} replace />
  return (
    <main ref={pageRef} className="record-page">
      <h1 className="record-page__title">기록</h1>
      <FocusCard summary={summary} />
      <WeeklySurveyCard done={summary?.weekly_survey_done ?? null} />
      <ChallengeRateCard />
      <RecordTabs />
      {/* key: 탭을 바꾸면 카드 상태(불러오는 중·오류)를 새로 시작 */}
      <RecordCard key={type.kind + today} today={today} type={type} week={summary?.logs[type.logType]} />
      {type.trendDisease && <RiskTrendCard key={`trend-${type.kind}`} disease={type.trendDisease} />}
      <MedicalNotice />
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

function RecordCard({ type, week, today }: { today: string; type: RecordType; week?: SummaryLog }) {
  const [load, setLoad] = useState<Load | null>(null)
  const [retryKey, setRetryKey] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    const { from, to } = recentRange(today)
    // 목록은 원래 기록(6-2), 그래프는 하루 평균(7-2) → 둘 다 같은 2주
    Promise.all([listHealthLogs(type.logType, from, to, controller.signal), getDailyPoints(type.logType, from, to, controller.signal)])
      .then(([logs, days]) => setLoad({ logs, days, from }))
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        setLoad({ error: error instanceof ApiError ? error.message : '기록을 불러오지 못했어요.' })
      })
    return () => controller.abort()
  }, [type, retryKey, today])

  const titleId = `record-${type.kind}-title`
  return (
    <section id={RECORD_CARD_ID} className="record-card" aria-labelledby={titleId}>
      <div className="record-card__head">
        <h2 id={titleId} className="record-card__title">
          {type.title}
          {type.logType === 'BLOOD_PRESSURE' && ' (집에서 잰 값)'}
        </h2>
        <span className="record-muted">최근 2주</span>
      </div>

      {load === null && <Skeleton label="기록을 불러오고 있어요." lines={[100, 70, 85, 60]} />}
      {load && 'error' in load && (
        <div role="alert">
          <p>{load.error}</p>
          <button type="button" className="record-link" onClick={() => setRetryKey((k) => k + 1)}>
            다시 불러오기
          </button>
        </div>
      )}
      {load && 'logs' in load && <WeekSummary type={type} log={week} />}
      {load && 'logs' in load && <RecordHistory today={today} type={type} logs={load.logs} days={load.days} from={load.from} />}
      {/* 챗봇을 꺼 두면 /chat이 /home으로 보내서 칩도 숨김 (#426 CodeRabbit) */}
      {isChatEnabled && load && 'logs' in load && week && (
        <Link className="ui-chip record-chip" to={`/chat?q=${encodeURIComponent(compareQuestion(type))}`}>
          지난주랑 비교해 줘
        </Link>
      )}

      <Link className="ui-btn ui-btn--secondary ui-btn--full" to={`/records/${type.kind}/new`}>
        + 오늘 {type.title} 기록하기
      </Link>
    </section>
  )
}

function WeekSummary({ type, log }: { type: RecordType; log?: SummaryLog }) {
  const cells = weekCells(type, log)
  if (!cells) return null
  return (
    <dl className="record-week" aria-label={`이번 주 ${type.title} 요약`}>
      {cells.map((cell) => (
        <div key={cell.label} className="record-week__cell">
          <dt>{cell.label}</dt>
          {cell.lines.map((line) => (
            <dd key={line}>{line}</dd>
          ))}
        </div>
      ))}
    </dl>
  )
}

function RecordHistory({ type, logs, days, from, today }: { today: string; type: RecordType; logs: HealthLog[]; days: DayPoint[]; from: string }) {
  if (logs.length === 0) return <p className="record-muted">최근 2주 동안 기록이 없어요. 오늘 처음 기록해 볼까요?</p>

  const last = logs[logs.length - 1]
  const at = (day: DayPoint) => dayPosition(day.date, from)
  const unusual = unusualLogsByDay(logs, type.logType)
  const point = (day: DayPoint, key: 'value' | 'value2', y: number) => {
    const raw = unusual.get(day.date)?.[key]
    // 이완기 값이 없는 날은 수축기 값으로 그리지만 판정은 원래 기록으로만 (#349 성은 리뷰)
    return {
      x: at(day),
      y,
      isToday: isTodayKst(day.date, today),
      flag: raw != null && isUnusualValue(type.logType, key, raw) ? raw : undefined,
    }
  }
  const series =
    type.logType === 'BLOOD_PRESSURE'
      ? [
          { label: '수축기', points: days.map((day) => point(day, 'value', day.value)) },
          { label: '이완기', points: days.map((day) => point(day, 'value2', day.value2 ?? day.value)) },
        ]
      : [{ label: type.title, points: days.map((day) => point(day, 'value', day.value)) }]
  const average = days.find((day) => isTodayKst(day.date, today))
  const recent = logs.slice(-LIST_LIMIT).reverse() // 최신이 위로

  return (
    <>
      <RecordChart
        series={series}
        isWhole={ROUND_TYPES.has(type.logType)}
        todayAverage={average && averageText(type, average.value, average.value2 ?? null)}
        summary={`최근 2주 ${type.title} 기록 ${logs.length}개, 마지막 ${formatLogValue(type, last.value, last.value2)}`}
        unusualNote={
          unusual.size > 0
            ? `빨간 점은 평소 범위를 크게 벗어난 기록이 있는 날이에요. ${[...unusual.values()]
                .map((log) => `${logTimeLabel(log.measured_at).split(' ').slice(0, 2).join(' ')} ${formatLogValue(type, log.value, log.value2)}`)
                .join(', ')}`
            : undefined
        }
      />
      <ul className="record-list" aria-label={`최근 ${type.title} 기록`}>
        {recent.map((log) => {
          const isToday = isTodayKst(log.measured_at, today)
          const label = logTimeLabel(log.measured_at)
          return (
            <li key={log.id} className={isToday ? 'record-list__row is-today' : 'record-list__row'}>
              <time className="record-muted" dateTime={log.measured_at}>
                {isToday ? <><span className="record-list__today">{TODAY}</span> {label.slice(-5)}</> : label}
              </time>
              <strong>{formatLogValue(type, log.value, log.value2)}</strong>
            </li>
          )
        })}
      </ul>
    </>
  )
}
