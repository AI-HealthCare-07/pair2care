// frontend/src/api/chat.ts
// 챗봇 토닥의 질문과 답 (api.md 13장, REQ-LLM-006). 답은 서버에 30일 저장 (13-3). 이어 묻기용 최근 3턴은 화면이 보냄 (13-1 history)
import { apiFetch, toApiError } from './client'
import { isChallengeDemo } from './challenges'
import { waitForTask } from './events'

// 서버 13-1, 13-2와 워커 CHATBOT_ANSWER가 붙음 (#379, #380). 문제가 생기면 false로 돌려 버튼과 화면을 끔 (가짜 모드는 그대로 열림)
export const CHAT_API_READY = true

/** 챗봇 버튼과 화면을 열어도 되는지 */
export const isChatEnabled = isChallengeDemo || CHAT_API_READY

/** 공통 틀 7절 멈출 때 8가지 */
export type HoldReason = 'crisis' | 'emergency' | 'prompt_attack' | 'out_of_scope' | 'medical' | 'no_evidence' | 'answer_check_failed' | 'llm_error'

export interface ChatAnswer {
  answer: string
  holdReason: HoldReason | null
  /** 이번 답에 쓴 Tool 이름 (13-2 tools). 답 아래 다음 행동 버튼을 고르는 데 씀 */
  tools?: string[]
  /** 기록 Tool을 한 종류로 불렀으면 그 종류 (13-2 log_type, 예: BLOOD_PRESSURE). "기록하러 가기"를 그 기록 화면으로 보냄 */
  logType?: string | null
  /** 기다리는 시간이 지나도 PENDING이면 실패로 확정하지 않고 작업 ID를 들고 있음 → "다시 확인하기"로 같은 답을 이어서 조회 (#375) */
  lateTaskId?: string
  /** 다음 질문 history에 넣을 답 (13-2 history_answer, #498). 서버가 DB 값으로 쓴 글(설문 진단 등)은 빠지거나 한 줄로 바뀜. 없으면 history에서 뺌 */
  historyAnswer?: string | null
  /** 109, 119 안내를 받은 서버 시각 (응답 Date 헤더). 지난 대화의 created_at과 비교해서 기기 시계를 쓰지 않음 */
  noticeAt?: number
}

export interface ChatTurn extends ChatAnswer {
  question: string
}

export const MAX_HISTORY_TURNS = 3
/** 13-1 history 답 한도. 답 확인에 걸려 Tool 문장을 이어 붙인 답은 500자를 넘을 수 있어 보낼 때만 자름 (#381 CodeRabbit) */
export const MAX_HISTORY_ANSWER = 500
/** 13-2 FAILED는 answer가 null이라 화면이 직접 보여 줌 (공통 틀 7절 llm_error와 같은 문장) */
export const FAILED_TEXT = '지금은 답을 만들지 못했어요. 잠시 뒤 다시 물어봐 주세요.'
/** 아직 PENDING일 때. 실패가 아니라 늦는 것이라 같은 질문을 다시 보내게 하지 않음 */
export const LATE_TEXT = '답이 늦어지고 있어요. 잠시 뒤 다시 확인해 주세요.'

/** history에 넣지 않는 턴 : 위기, 응급 증상, 공격(13-1 현지 리뷰), 답을 못 만든 턴(FAILED 문장이 다음 질문 맥락에 들어가지 않게, #373 현영 리뷰) */
const SKIP_IN_HISTORY: ReadonlySet<HoldReason | null> = new Set(['crisis', 'emergency', 'prompt_attack', 'llm_error'])

/** 13-1 history : 최근 3턴, 오래된 것부터. 답은 화면 글(answer)이 아니라 history_answer (#498) */
export function historyOf(turns: ChatTurn[]): { question: string; answer: string }[] {
  // 109, 119 안내 앞의 대화는 안 보냄 : 안내 뒤의 "응"이 그 앞에서 챗봇이 되물은 말에 대한 답으로 읽히지 않게 (12/24)
  const lastNotice = turns.findLastIndex(({ holdReason }) => holdReason === 'crisis' || holdReason === 'emergency')
  return turns
    .slice(lastNotice + 1)
    .filter((turn) => !SKIP_IN_HISTORY.has(turn.holdReason) && !turn.lateTaskId) // 아직 답이 없는 턴도 뺌
    .flatMap(({ question, historyAnswer }) => (historyAnswer ? [{ question, answer: historyAnswer.slice(0, MAX_HISTORY_ANSWER) }] : [])) // 없으면 뺌 (배포 전 답 포함)
    .slice(-MAX_HISTORY_TURNS)
}

/** "다시 확인하기"로 받은 답을 그 턴에만 넣음 (질문은 그대로, 다시 늦으면 lateTaskId도 새 답 것으로) */
export function withRecheckedAnswer(turns: ChatTurn[], index: number, answer: ChatAnswer): ChatTurn[] {
  return turns.map((turn, at) => (at === index ? { question: turn.question, ...answer } : turn))
}

/** 답을 기다리거나 늦은 답을 다시 확인하는 중엔 새 질문과 다른 턴 확인을 막음 (취소가 엉키지 않게) */
export function isChatBusy(pending: string | null, rechecking: number | null): boolean {
  return pending !== null || rechecking !== null
}

interface AnswerBody {
  task_id: string | null
  status: 'PENDING' | 'COMPLETED' | 'FAILED'
  answer: string | null
  hold_reason: HoldReason | null
  tools?: string[]
  log_type?: string | null
  history_answer?: string | null
}

const RECHECK_MS = 3000 // SSE 알림을 놓쳐도 이만큼마다 13-2를 직접 다시 봄 (waitForTask)
export const MAX_CHECKS = 20 // 3초 x 20 = 1분. 워커는 LLM 2번이라 보통 몇 초, 재시도까지 가면 더 걸림
export const MAX_WAIT_MS = 60_000 // 조회가 느려도 1분을 넘기지 않게 경과 시간으로도 끊음 (#381 CodeRabbit)

function toAnswer(body: AnswerBody, response: Response): ChatAnswer {
  if (body.status === 'COMPLETED' && body.answer !== null) {
    const answer: ChatAnswer = { answer: body.answer, holdReason: body.hold_reason, tools: body.tools ?? [], logType: body.log_type ?? null, historyAnswer: body.history_answer ?? null }
    const isNotice = body.hold_reason === 'crisis' || body.hold_reason === 'emergency'
    return isNotice ? { ...answer, noticeAt: Date.parse(response.headers.get('Date') ?? '') || Date.now() } : answer
  }
  return { answer: FAILED_TEXT, holdReason: 'llm_error' } // 서버가 확정한 FAILED
}

/** 같은 작업 ID로 답이 올 때까지 기다림. SSE task 이벤트가 오거나 3초가 지나면 13-2를 다시 봄 (12-6) */
export async function waitAnswer(taskId: string, signal?: AbortSignal): Promise<ChatAnswer> {
  const stop = signal ?? new AbortController().signal
  const started = Date.now()
  const late: ChatAnswer = { answer: LATE_TEXT, holdReason: null, lateTaskId: taskId }
  for (let check = 0; check < MAX_CHECKS && Date.now() - started < MAX_WAIT_MS; check++) {
    if (check > 0) await waitForTask((event) => event.task_id === taskId, RECHECK_MS, stop)
    let response: Response
    try {
      response = await apiFetch('/chat/answers/' + encodeURIComponent(taskId), { signal })
    } catch (problem) {
      if (stop.aborted) throw problem
      return late // 접수된 질문이라 조회가 끊겨도 작업 ID를 들고 "다시 확인하기"로 (#381 CodeRabbit)
    }
    // 404 : 10분이 지났거나 워커가 질문을 못 찾음 (13-2, 13-3 1번). 서버 문장을 그대로 보여 줌
    if (response.status === 404) return { answer: (await toApiError(response)).message, holdReason: 'llm_error' }
    if (!response.ok) return late
    const body: AnswerBody = await response.json()
    if (body.status !== 'PENDING') return toAnswer(body, response)
  }
  return late
}

/** 13-1로 묻고 답을 기다림. 위기 표현이면 13-1이 바로 200으로 답함 */
export async function askQuestion(question: string, turns: ChatTurn[], signal?: AbortSignal): Promise<ChatAnswer> {
  if (isChallengeDemo) return (await import('./chat.mock')).askQuestion(question, turns.at(-1)?.answer)
  const response = await apiFetch('/chat/questions', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question, history: historyOf(turns) }),
    signal,
  })
  if (!response.ok) throw await toApiError(response)
  const body: AnswerBody = await response.json()
  if (body.status !== 'PENDING' || !body.task_id) return toAnswer(body, response)
  return waitAnswer(body.task_id, signal)
}

/** 지난 대화 한 턴 (13-4). 이어 묻기에는 오늘 것만, 답 내용은 빼고 씀 (pastChat.ts todayTurns) */
export interface PastTurn {
  id: number
  question: string
  answer: string
  createdAt: string
}

export interface PastPage {
  /** 오래된 것부터 (화면에 그리는 순서) */
  turns: PastTurn[]
  nextCursor: number | null
}

/** 13-4 : 서버는 최신부터 20개씩 주고, 화면은 오래된 것부터 그림 */
export async function getPastTurns(cursor: number | null, signal?: AbortSignal): Promise<PastPage> {
  if (isChallengeDemo) return (await import('./chat.mock')).getPastTurns(cursor)
  const response = await apiFetch('/chat/messages' + (cursor === null ? '' : `?cursor=${cursor}`), { signal })
  if (!response.ok) throw await toApiError(response)
  const body: { items: { id: number; question: string; answer: string; created_at: string }[]; next_cursor: number | null } = await response.json()
  return {
    turns: body.items.map(({ id, question, answer, created_at }) => ({ id, question, answer, createdAt: created_at })).reverse(),
    nextCursor: body.next_cursor,
  }
}

/** 13-5 : 내 대화를 모두 지움. 되돌릴 수 없어서 화면이 먼저 물어봄 */
export async function clearPastTurns(): Promise<void> {
  if (isChallengeDemo) return (await import('./chat.mock')).clearPastTurns()
  const response = await apiFetch('/chat/messages', { method: 'DELETE' })
  if (!response.ok) throw await toApiError(response)
}
