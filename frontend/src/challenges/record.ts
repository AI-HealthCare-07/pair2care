// frontend/src/challenges/record.ts
// S-15 챌린지 상세의 기간, 내 기록 (8-9 상세 응답의 starts_on, ends_on, my_checks만 씀). 화면과 떼어 테스트하려고 따로 둠
// 12/10 : 상세에 체크 버튼만 있어서 기간, 설정, 기록이 안 보인다는 의견으로 추가
import { WEEKDAYS, weekStartOf } from './progress'

const DAY_MS = 86_400_000
const toTime = (date: string) => Date.parse(date + 'T00:00:00Z')
const fromTime = (time: number) => new Date(time).toISOString().slice(0, 10)

/** "2026-11-23" → "11월 23일" */
export function monthDay(date: string): string {
  const [, month, day] = date.split('-').map(Number)
  return `${month}월 ${day}일`
}

/**
 * 기간 한 줄 : "11월 23일 ~ 12월 20일" + 지금 어디쯤인지
 * isOver(직접 끝냄 포함)면 오늘 끝냈어도 끝난 챌린지로 (현지 #362). 시작하기 전에 끝냈으면 기간을 거꾸로 쓰지 않음 (#354)
 */
export function periodText(startsOn: string, endsOn: string | null, today: string, isOver = false): { range: string; where: string } {
  if (endsOn && endsOn < startsOn) return { range: '시작 전에 끝남', where: '시작하기 전에 끝낸 챌린지예요.' }
  const range = `${monthDay(startsOn)} ~ ${endsOn ? monthDay(endsOn) : '끝나는 날 없음'}`
  if (isOver || (endsOn && today > endsOn)) return { range, where: endsOn ? `${monthDay(endsOn)}에 끝난 챌린지예요.` : '끝난 챌린지예요.' }
  if (today < startsOn) return { range, where: `${monthDay(startsOn)}에 시작해요.` }
  const nth = (toTime(today) - toTime(startsOn)) / DAY_MS + 1
  if (!endsOn) return { range, where: `시작한 지 ${nth}일째예요.` }
  const total = (toTime(endsOn) - toTime(startsOn)) / DAY_MS + 1
  return { range, where: `${total}일 중 ${nth}일째예요.` }
}

export interface RecordWeek {
  weekStart: string
  days: { date: string; isChecked: boolean; isInPeriod: boolean }[] // 월~일, 기간 밖이나 오늘 뒤는 isInPeriod false
  checked: number
  isMet: boolean // 그 주 체크 수가 목표 이상
}

/**
 * 시작 주부터 (끝났으면 종료 주, 아니면 이번 주)까지 주별 기록, 최신 주가 위.
 * 목표 판정은 지금 목표 하나로 (개인 목표를 바꾼 이력은 상세 응답에 없음)
 */
export function recordWeeks(startsOn: string, endsOn: string | null, myChecks: string[], target: number, today: string): RecordWeek[] {
  const last = endsOn && endsOn < today ? endsOn : today
  if (last < startsOn) return []
  const checked = new Set(myChecks)
  const weeks: RecordWeek[] = []
  for (let week = toTime(weekStartOf(startsOn)); week <= toTime(last); week += 7 * DAY_MS) {
    const days = WEEKDAYS.map((_, i) => {
      const date = fromTime(week + i * DAY_MS)
      return { date, isChecked: checked.has(date), isInPeriod: date >= startsOn && date <= last }
    })
    const count = days.filter((day) => day.isChecked && day.isInPeriod).length
    weeks.push({ weekStart: fromTime(week), days, checked: count, isMet: count >= target })
  }
  return weeks.reverse()
}
