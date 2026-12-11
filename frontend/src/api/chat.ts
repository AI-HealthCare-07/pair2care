// frontend/src/api/chat.ts
// 건강 도우미 챗봇 질문과 답 (api.md 13장, REQ-LLM-006). 대화는 저장하지 않음 → 최근 3턴은 화면이 보냄 (13-1 history)
import { apiFetch, toApiError } from './client'
import { isChallengeDemo } from './challenges'

// 13-1 질문 API와 워커 CHATBOT_ANSWER가 생기면 true로 (12/11 기준 명세와 Tool만 있음). 그 전엔 가짜 모드에서만 버튼이 보임
export const CHAT_API_READY = false

const PREVIEW_KEY = 'pair2care-chat-preview'

/** 팀 미리보기 스위치 (12/11 주말 테스트용). 주소에 ?chat-preview=1을 붙여 한 번 열면 그 브라우저에서만 켜지고, =0이면 꺼짐.
 *  서버가 없는 동안엔 예시 답(chat.mock)만 나옴. 주소를 모르는 사용자에겐 안 보임 */
export function readChatPreview(search: string, storage: Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>): boolean {
  const asked = new URLSearchParams(search).get('chat-preview')
  if (asked === '1') storage.setItem(PREVIEW_KEY, '1')
  if (asked === '0') storage.removeItem(PREVIEW_KEY)
  return storage.getItem(PREVIEW_KEY) === '1'
}

function chatPreviewOnLoad(): boolean {
  try {
    return readChatPreview(window.location.search, window.localStorage)
  } catch {
    return false // 사생활 보호 모드 등 저장소를 못 쓰면 끔
  }
}

/** 서버 없이 예시 답으로 보여 주는 미리보기인지 (가짜 모드가 아닌 운영 화면에서 스위치를 켰을 때) */
export const isChatPreview = !isChallengeDemo && !CHAT_API_READY && chatPreviewOnLoad()
/** 챗봇 버튼과 화면을 열어도 되는지 (가짜 모드, 미리보기는 늘 열림) */
export const isChatEnabled = isChallengeDemo || CHAT_API_READY || isChatPreview

/** 공통 틀 7절 멈출 때 7가지 */
export type HoldReason = 'crisis' | 'prompt_attack' | 'out_of_scope' | 'medical' | 'no_evidence' | 'answer_check_failed' | 'llm_error'

export interface ChatAnswer {
  answer: string
  holdReason: HoldReason | null
}

export interface ChatTurn extends ChatAnswer {
  question: string
}

export const MAX_HISTORY_TURNS = 3
/** 13-2 FAILED는 answer가 null이라 화면이 직접 보여 줌 (공통 틀 7절 llm_error와 같은 문장) */
export const FAILED_TEXT = '지금은 답을 만들지 못했어요. 잠시 뒤 다시 물어봐 주세요.'

/** history에 넣지 않는 턴 : 위기, 공격(13-1 현지 리뷰), 답을 못 만든 턴(FAILED 문장이 다음 질문 맥락에 들어가지 않게, #373 현영 리뷰) */
const SKIP_IN_HISTORY: ReadonlySet<HoldReason | null> = new Set(['crisis', 'prompt_attack', 'llm_error'])

/** 13-1 history : 최근 3턴, 오래된 것부터 */
export function historyOf(turns: ChatTurn[]): { question: string; answer: string }[] {
  return turns
    .filter((turn) => !SKIP_IN_HISTORY.has(turn.holdReason))
    .slice(-MAX_HISTORY_TURNS)
    .map(({ question, answer }) => ({ question, answer }))
}

interface AnswerBody {
  task_id: string | null
  status: 'PENDING' | 'COMPLETED' | 'FAILED'
  answer: string | null
  hold_reason: HoldReason | null
}

const POLL_MS = 1000
const POLL_LIMIT = 30

/** 13-1로 묻고 답이 올 때까지 13-2를 확인. 위기 표현이면 13-1이 바로 200으로 답함 */
export async function askQuestion(question: string, turns: ChatTurn[], signal?: AbortSignal): Promise<ChatAnswer> {
  if (isChallengeDemo || isChatPreview) return (await import('./chat.mock')).askQuestion(question)
  const response = await apiFetch('/chat/questions', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question, history: historyOf(turns) }),
    signal,
  })
  if (!response.ok) throw await toApiError(response)
  let body: AnswerBody = await response.json()
  // shortcut: SSE(12-6) task 이벤트 대신 1초마다 13-2를 다시 봄, 공통 SSE 훅을 챗봇에도 붙일 때 바꿈
  for (let tries = 0; body.status === 'PENDING' && body.task_id && tries < POLL_LIMIT; tries++) {
    await new Promise((resolve) => setTimeout(resolve, POLL_MS))
    const next = await apiFetch('/chat/answers/' + encodeURIComponent(body.task_id), { signal })
    if (!next.ok) throw await toApiError(next)
    body = await next.json()
  }
  if (body.status !== 'COMPLETED' || body.answer === null) return { answer: FAILED_TEXT, holdReason: 'llm_error' }
  return { answer: body.answer, holdReason: body.hold_reason }
}
