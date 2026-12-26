// frontend/src/pages/RecordsPage.tsx
// S-19 기록 탭 (Figma M07) · REQ-DASH-001·002 · api.md 6-2
//  - 주소 /records/<kind> (kind: blood-pressure · blood-glucose · weight · steps · exercise · alcohol), /records만 오면 혈압으로
//  - 위 카드와 탭 줄은 layouts/RecordsLayout, 식단 탭(/records/meals)의 내용은 현지 님 MealsPage
//  - 카드: 최근 2주 그래프(7-2 하루 평균, 가로는 날짜) + 최근 기록 목록(6-2 원래 값) + [+ 오늘 ○○ 기록하기] → 입력 화면(M07-c)
//  - 목록 한 줄을 누르면 그 기록 고치기, 지우기 (6-3, RecordFormPage). 목록에 있는 최근 7개만
//  - 혈압 탭엔 고혈압, 혈당 탭엔 당뇨 위험도 추이 카드 (7-1, RiskTrendCard). 맨 위(RecordsLayout)에 있는 질환이면 여기선 뺌

import { useEffect, useState } from 'react'
import { Link, Navigate, useParams } from 'react-router-dom'
import { isChatEnabled } from '../api/chat'
import { ApiError } from '../api/client'
import { getDailyPoints, type DayPoint, type SummaryLog } from '../api/dashboard'
import { listHealthLogs, type HealthLog } from '../api/healthLogs'
import { useAuth } from '../auth/useAuth'
import RecordChart from '../components/record/RecordChart'
import RiskTrendCard from '../components/record/RiskTrendCard'
import '../components/record/record.css'
import { useRecordsOutlet } from '../layouts/recordsOutlet'
import { DEFAULT_RECORD_KIND, formatLogValue, isUnusualValue, recordTypeOf, type RecordType } from '../records/recordTypes'
import { averageText, compareQuestion, ROUND_TYPES, weekCells } from '../records/weekSummary'
import { TODAY } from '../records/labels'
import { dayPosition, isTodayKst, logTimeLabel, RECORD_CARD_ID, recentRange, unusualLogsByDay } from '../records/recordView'
import Skeleton from '../components/common/Skeleton'

const LIST_LIMIT = 7 // 목록엔 최근 7개만 (그래프는 2주 전부)

type Load = { logs: HealthLog[]; days: DayPoint[]; from: string } | { error: string }

export default function RecordsPage() {
  const { summary, today, topTrend } = useRecordsOutlet()
  const { kind } = useParams()
  const type = recordTypeOf(kind)
  if (!type) return <Navigate to={`/records/${DEFAULT_RECORD_KIND}`} replace />
  return (
    <>
      {/* key: 탭을 바꾸면 카드 상태(불러오는 중·오류)를 새로 시작 */}
      <RecordCard key={type.kind + today} today={today} type={type} week={summary?.logs[type.logType]} />
      {type.trendDisease && topTrend !== undefined && topTrend !== type.trendDisease && <RiskTrendCard key={`trend-${type.kind}`} disease={type.trendDisease} />}
    </>
  )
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
  const { state: auth } = useAuth()
  const userId = auth.status === 'authed' ? auth.me.id : undefined // 고치기 화면이 내 기록인지 볼 때 씀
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
      <p className="record-muted record-list__hint">기록을 누르면 고치거나 지울 수 있어요.</p>
      <ul className="record-list" aria-label={`최근 ${type.title} 기록`}>
        {recent.map((log) => {
          const isToday = isTodayKst(log.measured_at, today)
          const label = logTimeLabel(log.measured_at)
          return (
            <li key={log.id} className={isToday ? 'record-list__row is-today' : 'record-list__row'}>
              <time className="record-muted" dateTime={log.measured_at}>
                {isToday ? <><span className="record-list__today">{TODAY}</span> {label.slice(-5)}</> : label}
              </time>
              {/* 링크가 줄 전체를 덮음 (record.css .record-list__edit::after) */}
              <Link className="record-list__edit" to={`/records/${type.kind}/edit`} state={{ log, userId }} aria-label={`${label} ${formatLogValue(type, log.value, log.value2)} 고치기`}>
                <strong>{formatLogValue(type, log.value, log.value2)}</strong>
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <path d="M9 5l7 7-7 7" />
                </svg>
              </Link>
            </li>
          )
        })}
      </ul>
    </>
  )
}
