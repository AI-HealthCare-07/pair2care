// frontend/src/records/weekSummary.ts
// 기록 카드 그래프 위 이번 주 요약 세 칸 (Figma M07 개선안 1번): 평균(음주, 운동은 합계), 지난주보다, 기록 횟수
// 숫자는 7-3 logs 그대로. 지난주보다는 늘었다, 줄었다만 보여 주고 좋고 나쁨은 정하지 않음 (api.md 7-3, REQ-NFR-003)

import type { SummaryLog, WeekChange } from '../api/dashboard'
import { todayKst } from '../components/meal/mealSlots'
import type { RecordType } from './recordTypes'

export interface WeekCell {
  label: string
  lines: string[]
}

const WEEKDAYS = ['일', '월', '화', '수', '목', '금', '토'] // getUTCDay 순서
const ARROW: Record<WeekChange['direction'], string> = { UP: '↑', DOWN: '↓', SAME: '' }
const TOTAL_TYPES = new Set(['ALCOHOL', 'EXERCISE'])
/** 평균과 그래프 눈금을 정수로 보여 주는 기록 */
export const ROUND_TYPES = new Set(['BLOOD_PRESSURE', 'BLOOD_GLUCOSE', 'STEPS'])

/** 128.0 → "128", 3.5 → "3.5", 6120 → "6,120" */
function num(n: number): string {
  return n.toLocaleString('ko-KR', { maximumFractionDigits: 1 })
}

function change(name: string, value: WeekChange | undefined, unit = ''): string | null {
  if (!value) return null
  const prefix = name ? `${name} ` : ''
  const suffix = unit ? ` ${unit}` : ''
  return value.direction === 'SAME' ? `${prefix}같음` : `${prefix}${ARROW[value.direction]} ${num(value.difference)}${suffix}`
}

/** 평균 숫자 하나를 이번 주 평균 칸과 같은 반올림으로 (혈압, 혈당, 걸음은 정수, 그 밖은 소수 한 자리) */
function averageNumber(type: RecordType, n: number): string {
  return num(ROUND_TYPES.has(type.logType) ? Math.round(n) : n)
}

/** 그래프 아래 오늘 평균. 같은 카드의 이번 주 평균과 반올림을 맞춤 (12/22 QA, 122.7과 122가 섞여 보임) */
export function averageText(type: RecordType, value: number, value2: number | null): string {
  const main = value2 === null ? averageNumber(type, value) : `${averageNumber(type, value)}/${averageNumber(type, value2)}`
  return `${main} ${type.unit}`
}

/** 이번 주 기록이 없으면 null (요약 줄을 숨김) */
export function weekCells(type: RecordType, log: SummaryLog | undefined, today: string = todayKst()): WeekCell[] | null {
  if (!log) return null
  const isTotal = TOTAL_TYPES.has(type.logType) && log.total_value != null
  const round = (n: number) => averageNumber(type, n)
  const main =
    log.avg_value2 != null ? `${round(log.avg_value)}/${round(log.avg_value2)}` : round(isTotal ? log.total_value! : log.avg_value)
  const cells: WeekCell[] = [{ label: isTotal ? '이번 주 합계' : '이번 주 평균', lines: [`${main} ${type.unit}`] }]

  // undefined = 배포 전 응답이라 칸을 안 그림, null = 비교한 범위(지난주 같은 요일까지)에 같은 기록이 없음
  if (log.vs_last_week !== undefined) {
    const vs = log.vs_last_week
    const label = vsLastWeekLabel(today)
    const noRecord = `${label.replace(/보다$/, '')} 기록 없음` // 지난주 다른 요일엔 기록이 있을 수 있어서 범위를 적음 (12/28 현지 E2E)
    const lines =
      vs === null
        ? [noRecord]
        : type.logType === 'BLOOD_PRESSURE'
          ? [change('수축기', vs.systolic), change('이완기', vs.diastolic)]
          : [change('', TOTAL_TYPES.has(type.logType) ? vs.total : vs.average, type.unit)] // 혈압은 '수축기'가 앞에 있어 단위 없이도 읽힘 (#426 현영 리뷰)
    const shown = lines.filter((line): line is string => line !== null)
    cells.push({ label, lines: shown.length > 0 ? shown : [noRecord] })
  }

  const days = log.days_logged ?? log.count
  if (days != null) cells.push({ label: '이번 주 기록', lines: [log.days_logged != null ? `${days}일` : `${days}번`] })
  return cells
}

/**
 * "지난주보다" 칸 이름. 서버는 진행 중인 주엔 지난주도 오늘과 같은 요일까지만 비교함 (#357, 12/15 현지 E2E에서 "계산 오류"로 보임)
 * → 비교한 범위를 이름에 넣음 (12/15 지연) : 월요일 "지난주 월요일보다", 화~토 "지난주 월~화보다", 일요일은 두 주 다 차서 "지난주보다"
 */
export function vsLastWeekLabel(today: string): string {
  const weekday = new Date(`${today}T00:00:00Z`).getUTCDay()
  if (weekday === 0) return '지난주보다'
  if (weekday === 1) return '지난주 월요일보다'
  return `지난주 월~${WEEKDAYS[weekday]}보다`
}

/** 그래프 아래 칩 → 챗봇 입력칸에 미리 넣을 질문 (Figma M07 개선안 7번) */
export function compareQuestion(type: RecordType): string {
  return `지난주랑 비교해서 이번 주 ${type.title} 어땠어?`
}
