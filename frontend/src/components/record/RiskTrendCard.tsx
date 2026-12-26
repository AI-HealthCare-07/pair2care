// frontend/src/components/record/RiskTrendCard.tsx
// 기록 탭 아래 "혈압(혈당) 관리 지수 추이" 카드 (Figma M07) · api.md 7-1, 5-3
//  - 최근 4주 칸을 늘 4개, 주마다 마지막 예측 1개를 막대로, 막대 위에 단계 글자 (예측 없는 주는 점선 빈 칸과 "설문 없음", 12/18)
//  - 마지막 점이 직전 막대보다, 그리고 5-3 previous보다도 낮을 때만 "낮아졌어요" + 달라진 응답 (REQ-NFR-003)
//  - 5-3 상세를 못 불러오면 문구만 빼고 막대는 보여 줌
//  - 막대 아래 건강 나이 첫 점 → 마지막 점 한 줄 (7-1 health_age, #214). 사실만, 평가 말 없음
//  - 진단받은 질환(managed)은 막대 대신 "○○ 관리 지수 추이" 제목 + 왜 막대가 없는지 회색 한 줄 (S-18, 12/11 지연 님 의견).
//    맨 위 맞춤 카드 제목이 이미 "○○ 관리 중"이라 같은 말을 두 번 쓰지 않음 (#359 지연 님)
//    예측이 하나도 없으면 숨김
//  - 기록 탭 맨 위(story)에서는 "지금 어때요?" 결론 문장 + "무엇이 달라졌나요?" 칸 (12/26, records/dashboardStory.ts)

import { useEffect, useState, type ReactNode } from 'react'
import { useLocation } from 'react-router-dom'
import { getRiskTrend, type TrendPoint } from '../../api/dashboard'
import { predictionsApi } from '../../api/predictionsApi'
import type { Disease } from '../../api/predictions'
import { INDEX_NAME_BY_DISEASE, LEVEL_LABEL, LEVEL_MESSAGE } from '../../prediction/labels'
import {
  barPercent,
  CHANGE_TITLE,
  changeNote,
  movedPrediction,
  healthAgeTrendText,
  MANAGED_TREND_NOTE,
  TREND_WEEKS,
  trendCardKind,
  trendSlots,
  weekLabel,
  type ChangeNote,
} from '../../records/riskTrend'
import { storyTitle } from '../../records/dashboardStory'
import { CARD_NOTICE, isElevated } from '../../records/focusCard'
import ChangeList from '../common/ChangeList'
import Skeleton from '../common/Skeleton'

interface Trend {
  managed?: false
  points: TrendPoint[]
  note: ChangeNote | null // 막대와 5-3 change가 같은 쪽으로 움직였을 때만
}

interface Props {
  disease: Disease | undefined // undefined면 어느 질환인지 아직 불러오는 중
  story?: { week: ReactNode; fallback: ReactNode } // 화면 맨 위 카드일 때만. 제목을 결론 문장으로, 아래에 "무엇이 달라졌나요" 칸(week)을 붙임. 추이가 없으면 fallback
}

export default function RiskTrendCard({ disease, story }: Props) {
  const [trend, setTrend] = useState<Trend | { managed: true } | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  // 못 불러왔으면 기록 탭을 옮길 때 다시 불러옴 (맨 위 카드는 탭을 옮겨도 그대로 남아 있음)
  const { pathname } = useLocation()
  const [seenPath, setSeenPath] = useState(pathname)
  const [hasFailed, setHasFailed] = useState(false)
  const [attempt, setAttempt] = useState(0)
  if (pathname !== seenPath) {
    setSeenPath(pathname)
    if (hasFailed) {
      setHasFailed(false)
      setAttempt(attempt + 1)
    }
  }

  useEffect(() => {
    if (!disease) return
    let ignore = false
    async function load() {
      const series = (await getRiskTrend(TREND_WEEKS)).find((s) => s.disease === disease)
      const kind = trendCardKind(series)
      if (kind === 'MANAGED') return { managed: true as const }
      if (kind === null || !series) return null
      const moved = movedPrediction(series.points)
      let note: ChangeNote | null = null
      if (moved !== null) {
        try {
          const found = changeNote(await predictionsApi.getPrediction(moved.id))
          note = found?.change === moved.change ? found : null
        } catch {
          // 상세는 문구용이라 실패해도 막대는 그대로 보여 줌
        }
      }
      return { points: series.points, note }
    }
    load()
      .then((next) => {
        if (!ignore) setTrend(next)
      })
      .catch(() => {
        // 추이는 보조 카드라 못 불러오면 조용히 숨김 (위 기록 카드는 그대로)
        if (!ignore) setHasFailed(true)
      })
      .finally(() => {
        if (!ignore) setIsLoading(false)
      })
    return () => {
      ignore = true
    }
  }, [disease, attempt])

  if (story && isLoading) // 맨 위라 자리를 잡아 둬서 아래 카드가 밀리지 않게 함
    return (
      <section className="record-card trend-loading" aria-busy="true" aria-label="관리 지수 추이">
        <Skeleton label="관리 지수 추이를 불러오고 있어요." lines={[45, 100, 100, 100, 60]} />
      </section>
    )
  if (!trend || !disease) return story?.fallback ?? null
  const titleId = `trend-${disease}-title`
  if (trend.managed)
    return (
      <section className="record-card" aria-labelledby={titleId}>
        <h2 id={titleId} className="record-card__title">
          {INDEX_NAME_BY_DISEASE[disease]} 추이
        </h2>
        <p className="record-muted">{MANAGED_TREND_NOTE}</p>
      </section>
    )
  const last = trend.points[trend.points.length - 1]
  const ageText = healthAgeTrendText(trend.points)
  const showsAdvice = story !== undefined && isElevated(last.level)

  const card = (
    <section className="record-card" aria-labelledby={titleId}>
      <div className="record-card__head">
        <h2 id={titleId} className="record-card__title">
          {story && <span className="story-step">지금 어때요?</span>}
          {story ? storyTitle(disease, trend.points, trend.note) : `${INDEX_NAME_BY_DISEASE[disease]} 추이`}
        </h2>
        <span className="record-muted">최근 {TREND_WEEKS}주</span>
      </div>
      <ol className="trend-bars" aria-label={`주별 ${INDEX_NAME_BY_DISEASE[disease]}, 마지막 ${LEVEL_LABEL[last.level]}`}>
        {trendSlots(trend.points).map(({ weekStart, point }) => (
          <li key={weekStart} className="trend-bars__item">
            <span className={`trend-bars__level trend-bars__level--${point?.level ?? 'NONE'}`}>
              {point ? LEVEL_LABEL[point.level] : '설문 없음'}
            </span>
            <span className={`trend-bars__track${point ? '' : ' trend-bars__track--empty'}`} aria-hidden="true">
              {point && <span className={`trend-bars__bar trend-bars__bar--${point.level}`} style={{ height: `${barPercent(point.score)}%` }} />}
            </span>
            <span className="trend-bars__label">{weekLabel(weekStart)}</span>
          </li>
        ))}
      </ol>
      {ageText && <p className="trend-age">{ageText}</p>}
      {showsAdvice && <p className="trend-age">{LEVEL_MESSAGE[last.level]}</p>}
      {showsAdvice && <p className="record-muted focus-card__notice">{CARD_NOTICE}</p>}
      {trend.note && !story && (
        <div className="trend-note">
          <p className="trend-note__title">{CHANGE_TITLE[trend.note.change]}</p>
          <ChangeList rows={trend.note.rows} />
        </div>
      )}
    </section>
  )
  if (!story) return card
  return (
    <>
      {card}
      <section className="record-card story-changes" aria-labelledby="story-changes-title">
        <h2 id="story-changes-title" className="story-step">
          {trend.note ? '무엇이 달라졌나요?' : '이번 주 기록'}
        </h2>
        {trend.note && <ChangeList rows={trend.note.rows} title="지난번 설문과 달라진 답" />}
        {story.week}
      </section>
    </>
  )
}
