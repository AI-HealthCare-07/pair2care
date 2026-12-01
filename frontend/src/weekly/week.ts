// frontend/src/weekly/week.ts
// 주 계산 (KST 월요일). 6-4·6-5 week_start, 7-3 weekly_survey_done이 모두 "월~일 한 주, 월요일 날짜" 기준 (12/1 팀 결정)

import { dateInSeoul } from '../api/challenges'

/** "2026-12-03" → 그 주 월요일 "2026-11-30". 날짜 문자열만 다뤄서 시간대 영향 없음 */
export function mondayOf(day: string): string {
  const [year, month, date] = day.split('-').map(Number)
  const utc = new Date(Date.UTC(year, month - 1, date))
  const sinceMonday = (utc.getUTCDay() + 6) % 7 // 월 0 … 일 6
  utc.setUTCDate(utc.getUTCDate() - sinceMonday)
  return utc.toISOString().slice(0, 10)
}

/** 오늘(KST)이 속한 주의 월요일. 설문한 날이 속한 주로 주간 기록을 저장 (12/1 현영 님·지연 님) */
export function thisMondayInSeoul(): string {
  return mondayOf(dateInSeoul())
}
