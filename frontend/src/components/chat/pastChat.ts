// 지난 대화 (api.md 13-4) 날짜 구분선과 합치기
import type { ChatTurn, PastTurn } from '../../api/chat'
import { seoulDate } from '../../records/recordView'

/** "12월 15일", 오늘이면 "오늘" */
export function dayLabel(date: string, today: string): string {
  if (date === today) return '오늘'
  const [, month, day] = date.split('-').map(Number)
  return `${month}월 ${day}일`
}

/** KST 날짜가 바뀌는 첫 턴에만 구분선 글자를 붙임 */
export function withDayLabels(turns: PastTurn[], today: string): (PastTurn & { label: string | null })[] {
  return turns.map((turn, index) => {
    const date = seoulDate(turn.createdAt)
    const isNewDay = index === 0 || seoulDate(turns[index - 1].createdAt) !== date
    return { ...turn, label: isNewDay ? dayLabel(date, today) : null }
  })
}

/** 불러오기를 다시 했을 때 이 화면에서 이미 보고 있는 턴이 두 번 나오지 않게 뺌 */
export function withoutShown(past: PastTurn[], shown: ChatTurn[]): PastTurn[] {
  return past.filter((turn) => !shown.some(({ question, answer }) => question === turn.question && answer === turn.answer))
}
