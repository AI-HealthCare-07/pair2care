// frontend/src/components/record/WeekRecordLine.tsx
// "무엇이 달라졌나요?" 칸의 이번 주 혈압(혈당)과 식단 (7-3 logs, vs_last_week, meal)
import type { DashboardSummary } from '../../api/dashboard'
import type { Disease } from '../../api/predictions'
import { weekRecord } from '../../records/dashboardStory'
import { mealLine } from '../../records/focusCard'
import { RECORD_TYPES } from '../../records/recordTypes'

export default function WeekRecordLine({ disease, summary, today }: { disease: Disease; summary: DashboardSummary; today: string }) {
  const type = RECORD_TYPES.find((t) => t.trendDisease === disease)
  if (!type) return null
  const record = weekRecord(type, summary.logs[type.logType], today)
  const meal = mealLine(disease, summary.meal)
  return (
    <>
      <div className="story-week">
        <span>이번 주 {type.title} 평균</span>
        {record ? (
          <span className="story-week__value">
            <strong>{record.value}</strong>
            {record.versus && <span className="record-muted">{record.versus}</span>}
          </span>
        ) : (
          <span className="record-muted">아직 기록이 없어요</span>
        )}
      </div>
      {meal && <p className="story-week">{meal}</p>}
    </>
  )
}
