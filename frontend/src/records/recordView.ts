// frontend/src/records/recordView.ts
// 기록 탭 화면 규칙 (DB·화면 없이 테스트하는 순수 함수): 조회 기간, 그래프 좌표, 날짜 문구, 입력 기본 시각

import type { DailyLogType, HealthLog, HealthLogChanges } from '../api/healthLogs'
import { unusualDistance } from './recordTypes'

const seoulDay = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul' })
export const CHART_DAYS = 14 // Figma M07 "최근 2주"

/** 그래프·목록 조회 기간: 오늘 포함 최근 14일 (KST 날짜, 양끝 포함 → api.md 6-2) */
export function recentRange(today: string): { from: string; to: string } {
  const start = Date.parse(today + 'T00:00:00+09:00') - (CHART_DAYS - 1) * 86_400_000
  return { from: seoulDate(new Date(start)), to: today }
}

/** 그래프 점 하나: x는 0~1 (기간 안의 위치), y는 값 */
export interface ChartPoint {
  x: number
  y: number
  isToday?: boolean
  flag?: number // 그날 원래 기록 중 평소 범위를 크게 벗어난 값 → 빨간 점과 이 값 (점 y는 하루 평균이라 따로)
}

/**
 * 값 여러 줄(혈압은 수축기·이완기 2줄)을 같은 눈금으로 SVG 좌표 문자열로 바꿈. 큰 값이 위.
 * x는 날짜 위치라서 빠진 날은 간격이 벌어짐 (#139 현영 님 리뷰). 위아래 값이 같으면 가운데.
 */
export function chartLines(series: ChartPoint[][], width: number, height: number, pad = 8): string[] {
  const ys = series.flat().map((point) => point.y)
  if (ys.length === 0) return series.map(() => '')
  const min = Math.min(...ys)
  const max = Math.max(...ys)
  const toY = (v: number) => (max === min ? height / 2 : pad + ((max - v) / (max - min)) * (height - pad * 2))
  const round = (v: number) => Math.round(v * 10) / 10
  return series.map((points) =>
    points.map((point) => `${round(pad + point.x * (width - pad * 2))},${round(toY(point.y))}`).join(' '),
  )
}

/**
 * 세로축 눈금: chartLines와 같은 눈금이라 위=최댓값, 가운데, 아래=최솟값 (값이 하나뿐이면 가운데 하나).
 * 정수면 그대로, 아니면 소수 첫째 자리. 위에서 아래 순서. isWhole이면(혈압, 혈당, 걸음) 평균 칸처럼 정수로 (12/22 QA)
 * 범위가 좁아 글자가 같아지는 눈금은 한 번만 (98, 99의 가운데 98.5 → 99, #574 현영 리뷰)
 */
export function chartTicks(series: ChartPoint[][], isWhole = false): string[] {
  const ys = series.flat().map((point) => point.y)
  if (ys.length === 0) return []
  const min = Math.min(...ys)
  const max = Math.max(...ys)
  const label = (v: number) => (isWhole || Number.isInteger(v) ? String(Math.round(v)) : (Math.round(v * 10) / 10).toFixed(1))
  // 값이 소수 첫째 자리까지라 10배 정수로 가운데를 구함 (64.6·64.3 → 64.44999… 대신 64.5, #185 현지 리뷰)
  const mid = Math.round((Math.round(max * 10) + Math.round(min * 10)) / 2) / 10
  return [...new Set([label(max), label(mid), label(min)])]
}

/** "2026-11-18"이 기간 시작일(from)에서 며칠째인지 → 0~1 (CHART_DAYS 기준) */
export function dayPosition(date: string, from: string): number {
  const days = (Date.parse(date) - Date.parse(from)) / 86_400_000
  return Math.min(1, Math.max(0, days / (CHART_DAYS - 1)))
}

/** "2026-11-19T07:40:00+09:00" → "11월 19일 07:40" (서울 기준) */
export function logTimeLabel(measuredAt: string): string {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: 'Asia/Seoul',
    month: 'numeric',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).formatToParts(new Date(measuredAt))
  const get = (type: string) => parts.find((p) => p.type === type)?.value ?? ''
  return `${get('month')}월 ${get('day')}일 ${get('hour')}:${get('minute')}`
}

/** datetime-local 입력칸 기본값·최댓값: 지금(서울) "2026-11-19T07:40" — 서버는 시간대 없는 값을 KST로 봄 (api.md 6-1) */
export function nowInSeoulInput(now = new Date()): string {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Seoul',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).formatToParts(now)
  const get = (type: string) => parts.find((p) => p.type === type)?.value ?? ''
  return `${get('year')}-${get('month')}-${get('day')}T${get('hour')}:${get('minute')}`
}

/**
 * 고치기에서 6-3으로 보낼 것 : 바뀐 칸만. 하나도 안 바뀌었으면 null (서버를 안 부름)
 * 입력칸 시각은 분까지라, 시각을 안 건드렸으면 보내지 않아야 초가 0으로 바뀌지 않음
 */
export function changedFields(log: HealthLog, next: { value: number; value2?: number; measuredAt: string; memo: string }): HealthLogChanges | null {
  const changes: HealthLogChanges = {}
  if (next.value !== log.value) changes.value = next.value
  if (next.value2 !== undefined && next.value2 !== log.value2) changes.value2 = next.value2
  if (next.measuredAt !== nowInSeoulInput(new Date(log.measured_at))) changes.measured_at = next.measuredAt
  const memo = next.memo.trim()
  if (next.memo !== (log.memo ?? '') && memo !== (log.memo ?? '')) changes.memo = memo || null // 안 건드린 메모의 공백은 그대로 (#670 CodeRabbit)
  return Object.keys(changes).length > 0 ? changes : null
}

/** "2026-11-19T07:40:00+09:00" → "2026-11-19" (서울 날짜, 7-2 bucket=day의 date와 같은 기준) */
export function seoulDate(measuredAt: string | Date): string {
  return seoulDay.format(new Date(measuredAt))
}

/** 일평균은 서울 날짜이고 개별 측정 시각은 서울 날짜로 변환해 비교함 */
export function isTodayKst(value: string, today: string): boolean {
  return (value.length === 10 ? value : seoulDate(value)) === today
}

/**
 * 날짜별로 평소 범위를 가장 크게 벗어난 원래 기록 하나 (없는 날은 빠짐).
 * 그래프 점은 하루 평균이라 같은 날 400과 100을 넣으면 250이 돼서 안 보임 → 원래 기록으로 판정 (#349 현지, CodeRabbit 리뷰)
 */
export function unusualLogsByDay(logs: HealthLog[], logType: DailyLogType): Map<string, HealthLog> {
  const score = (log: HealthLog) =>
    unusualDistance(logType, 'value', log.value) + (log.value2 === null ? 0 : unusualDistance(logType, 'value2', log.value2))
  const byDay = new Map<string, HealthLog>()
  for (const log of logs) {
    if (score(log) === 0) continue
    const day = seoulDate(log.measured_at)
    const prev = byDay.get(day)
    if (!prev || score(log) > score(prev)) byDay.set(day, log)
  }
  return byDay
}

/** 기록 항목 탭 줄의 ‹ › 버튼 한 번에 움직일 거리 (보이는 폭의 60%, 왼쪽은 음수) */
export function tabScrollStep(direction: 'left' | 'right', visibleWidth: number): number {
  const step = visibleWidth * 0.6
  return direction === 'left' ? -step : step
}

/** 기록 화면 아래 기록 카드(그래프, 기록하기)의 id. 맨 위 카드 링크가 여기로 내려옴 */
export const RECORD_CARD_ID = 'record-card'

/** 맨 위 카드 "○○ 기록 보기" 링크 : 탭만 바뀌고 화면은 맨 위라 아무 일 없어 보이던 것 (12/15 성은 배포 점검)
 *  hash가 있으면 ScrollRestoration이 그 id로 내려감 */
export function toRecordCard(path: string): { pathname: string; hash: string } {
  return { pathname: path, hash: `#${RECORD_CARD_ID}` }
}
