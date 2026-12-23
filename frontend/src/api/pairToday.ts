// frontend/src/api/pairToday.ts
// 홈 짝꿍 카드(api.md 8-5c)와 짝꿍 응원(8-12). 짝꿍에게는 닉네임, 오늘 했는지, 함께 채운 칸, 응원 글만 보임 (REQ-PAIR-003)
import { isChallengeDemo } from './challenges'
import { ApiError, apiFetch, toApiError } from './client'
import { readCrisisNotice, type CrisisNotice } from './crisisNotice'
import type { PairPartner } from './pairs'

export const CHEER_MAX = 50

/** 8-12 GET. 고를 말은 서버가 상황에 맞게 3개, 지금 보낼 수 없으면 빈 목록 */
export interface Cheers {
  cheer_options: string[]
  sent_cheer: string | null
  received_cheer: string | null
  is_received_yesterday: boolean // 받은 응원이 어제 온 것인지
}

/** 8-5c. 어떤 상황인지는 서버가 정함 */
export interface PairToday extends Cheers {
  state: 'INVITED' | 'TOGETHER' | 'WAITING' | 'NO_CHALLENGE' | 'NO_PAIR'
  partner: PairPartner | null
  challenge: { id: number; title: string; filled: number | null; total: number | null } | null
  i_checked_today: boolean | null
  partner_checked_today: boolean | null
}

const loadMock = () => import('./pairToday.mock')

export async function readPairToday(signal: AbortSignal): Promise<PairToday> {
  if (isChallengeDemo) return (await loadMock()).readPairToday()
  const response = await apiFetch('/pairs/today', { signal })
  if (!response.ok) throw await toApiError(response)
  return response.json()
}

export async function readCheers(challengeId: number, signal: AbortSignal): Promise<Cheers> {
  if (isChallengeDemo) return (await loadMock()).readCheers(challengeId)
  const response = await apiFetch(`/challenges/${challengeId}/cheers`, { signal })
  if (!response.ok) throw await toApiError(response)
  return response.json()
}

export type CheerResult =
  | { kind: 'sent'; message: string }
  | { kind: 'crisis'; message: string; notice: CrisisNotice } // 저장도 전송도 안 됨 (REQ-NFR-015)
  | { kind: 'failed'; message: string; closed: boolean } // closed : 다시 눌러도 같은 거절 → 버튼을 없앰

/** 8-12 POST. 정해진 말도 직접 쓴 말도 같음. 공백 정리는 서버가 하고, 저장한 글을 돌려줌 */
export async function sendCheer(challengeId: number, message: string): Promise<CheerResult> {
  try {
    if (isChallengeDemo) return (await loadMock()).sendCheer(challengeId, message)
    const response = await apiFetch(`/challenges/${challengeId}/cheers`, { method: 'POST', body: JSON.stringify({ message }) })
    if (response.ok) return { kind: 'sent', message: ((await response.json()) as { sent_cheer: string }).sent_cheer }
    const notice = readCrisisNotice(await response.clone().json().catch(() => null))
    const problem = await toApiError(response)
    return notice
      ? { kind: 'crisis', message: problem.message, notice }
      : { kind: 'failed', message: problem.message, closed: [404, 409, 429].includes(problem.status) }
  } catch (problem) {
    return { kind: 'failed', message: problem instanceof ApiError ? problem.message : '응원을 보내지 못했어요. 잠시 후 다시 시도해 주세요.', closed: false }
  }
}
