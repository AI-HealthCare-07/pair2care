// frontend/src/challenges/progress.ts
// 8-11 함께 채운 칸 화면용 순수 함수 (S-15 상세, S-17). 화면과 떼어 테스트하려고 따로 둠
import type { Weekday } from '../api/challenges'

export const WEEKDAYS: Weekday[] = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN']
export const WEEKDAY_LABEL: Record<Weekday, string> = { MON: '월', TUE: '화', WED: '수', THU: '목', FRI: '금', SAT: '토', SUN: '일' }

/** YYYY-MM-DD가 속한 주의 월요일 (8-11 week_start). 날짜만 다뤄서 시간대 영향 없음 */
export function weekStartOf(date: string): string {
  const day = new Date(date + 'T00:00:00Z')
  const fromMonday = (day.getUTCDay() + 6) % 7 // 일요일 0 → 6, 월요일 1 → 0
  day.setUTCDate(day.getUTCDate() - fromMonday)
  return day.toISOString().slice(0, 10)
}

/** 그 날짜의 요일 코드 */
export function weekdayOf(date: string): Weekday {
  return WEEKDAYS[(new Date(date + 'T00:00:00Z').getUTCDay() + 6) % 7]
}

/** ●●○ 칸 : 목표 수만큼 칸을 만들고 채운 만큼 true. 목표를 넘긴 체크는 칸에 안 더함 (8-11) */
export function slots(filled: number, target: number): boolean[] {
  const size = Math.max(0, target)
  return Array.from({ length: size }, (_, index) => index < Math.min(filled, size))
}

/** 이번 주에 모두 체크한 요일 (월요일부터). 혼자면 함께한 날이 아니라서 빈 배열 */
export function sharedDays(members: { checked_days: Weekday[] }[]): Weekday[] {
  return members.length < 2 ? [] : WEEKDAYS.filter((day) => members.every((member) => member.checked_days.includes(day)))
}

/** 화면에 읽어 줄 한 줄 : "현영님 3칸 중 1칸, 화요일" */
export function memberSummary(member: { nickname: string; is_me: boolean; filled: number; target: number; checked_days: Weekday[] }): string {
  const who = member.is_me ? '나' : `${member.nickname}님`
  const days = member.checked_days.map((day) => WEEKDAY_LABEL[day]).join(', ')
  return `${who} ${member.target}칸 중 ${Math.min(member.filled, member.target)}칸` + (days ? `, ${days}요일` : '')
}

/** 화면 기준 날짜로 종료 여부, 체크 가능을 다시 계산 (#353). 불러올 때 이미 막힌 것(끝남, 참여 안 함)은 그대로 막음 */
export function withToday<T extends { isOver: boolean; canCheck: boolean; startsOn: string; endsOn: string | null }>(challenge: T, today: string): T {
  const isOver = challenge.isOver || (challenge.endsOn !== null && today > challenge.endsOn)
  return { ...challenge, isOver, canCheck: challenge.canCheck && !isOver && today >= challenge.startsOn }
}
