// 지난 대화 (api.md 13-4) 날짜 구분선과 합치기
import type { ChatTurn, PastTurn } from '../../api/chat'
import { seoulDate } from '../../records/recordView'
import { ASK_BACK } from './nextActions'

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

/** 서버 HISTORY_SERVER_ANSWER(pipeline.py)와 같은 글 : 답 내용 대신 넣어 질문만 문맥으로 남김 (#498) */
export const PAST_ANSWER = '(앱이 저장된 값으로 바로 보여 준 답이라 내용은 넣지 않았어요)'

/** 마지막 109, 119 안내를 받은 서버 시각. 다시 들어와도 그 앞 대화에는 안 이어지게 함 (#639 현영 리뷰, CodeRabbit).
 *  위기 안내를 받은 흔적이 기기에 남지 않게 브라우저에 저장하지 않고 메모리에만 둠 */
// shortcut: 새로고침하거나 앱을 다시 켜면 잊음, 그래도 막아야 하면 서버가 안내 시각을 내려 주기
// shortcut: 안내가 오는 동안 다른 탭에서 저장된 턴, 안내 전에 물었지만 답이 늦게 저장된 턴은 못 거름. 막으려면 서버가 질문 접수 시각을 내려 주기 (#657 CodeRabbit)
// 안내 시각(Date 헤더)은 초까지라 같은 초의 대화는 앞인지 뒤인지 모름 → 안전하게 뺌 (todayTurns)
let lastNoticeAt = 0
export function rememberNotice(at: number): void {
  lastNoticeAt = at
}

/** 다시 들어와도 이어 묻게 오늘 대화를 history용 턴으로 바꿈 (13-4, 오늘만 : #444 현지 리뷰).
 *  저장된 답에는 LLM에 안 보내는 설문 진단 글이 섞일 수 있어 빼고, 맨 끝 되묻기 한 줄만 남겨 "응"을 알아듣게 함 */
export function todayTurns(past: PastTurn[], today: string): ChatTurn[] {
  const nextSecond = Math.floor(lastNoticeAt / 1000) * 1000 + 1000 // Date 헤더가 없으면 기기 시각이라 밀리초가 있음
  return past
    .filter((turn) => seoulDate(turn.createdAt) === today && Date.parse(turn.createdAt) >= nextSecond)
    .map(({ question, answer }) => {
      const lastLine = answer.slice(answer.lastIndexOf('\n') + 1)
      const isAskBack = ASK_BACK.test(lastLine)
      return { question, answer, holdReason: null, historyAnswer: isAskBack ? `${PAST_ANSWER}\n${lastLine}` : PAST_ANSWER }
    })
}

/** 불러오기를 다시 했을 때 이 화면에서 이미 보고 있는 턴이 두 번 나오지 않게 뺌 */
export function withoutShown(past: PastTurn[], shown: ChatTurn[]): PastTurn[] {
  return past.filter((turn) => !shown.some(({ question, answer }) => question === turn.question && answer === turn.answer))
}
