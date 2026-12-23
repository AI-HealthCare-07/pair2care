// frontend/src/api/pairs.ts
// 짝꿍 초대와 관리 (api.md 8-2~8-6, S-16). 짝꿍에게 보이는 건 닉네임뿐 (REQ-PAIR-003)
import { ApiError, apiFetch, toApiError } from './client'
import { isChallengeDemo } from './challenges'

// 짝꿍 관계 API(8-2~8-6)는 #299로 서버에 생김 (12/8)
export const PAIR_API_READY = true
// 짝꿍 챌린지 API : 8-7 PAIR 만들기, 8-8 수락·거절·혼자 계속(#434), 8-11 함께 채운 칸(#471)이 v1.5.18로 배포됨 → 켬 (12/17)
export const PAIR_CHALLENGE_API_READY = true
/** 짝꿍 탭, 초대 링크 화면을 열어도 되는지 (가짜 모드는 늘 열림) */
export const isPairEnabled = isChallengeDemo || PAIR_API_READY
/** 챌린지를 짝꿍과 함께 만들고 함께 채운 칸을 보여도 되는지 (가짜 모드는 늘 열림) */
export const isPairChallengeEnabled = isChallengeDemo || PAIR_CHALLENGE_API_READY

export interface PairPartner {
  user_id: number
  nickname: string
}

export interface Pair {
  pair_id: number
  status: 'PENDING' | 'ACCEPTED' | 'ENDED'
  partner: PairPartner | null // PENDING(내가 보낸 초대)이면 아직 없음
  invite_url?: string | null // PENDING에만. 이메일 초대는 null (서버가 링크를 저장하지 않음, 8-5)
  created_at?: string
  accepted_at?: string | null
}

export interface CreatedInvite {
  pair_id: number
  invite_code: string
  invite_url: string
  status: 'PENDING'
  created_at: string
}

export interface InvitePreview {
  requester_nickname: string
  status: 'PENDING' | 'ACCEPTED' | 'ENDED' | 'EXPIRED'
  expires_at: string
}

const loadMock = () => import('./pairs.mock')

/** 8-2 초대 링크 만들기 */
export async function createInvite(): Promise<CreatedInvite> {
  if (isChallengeDemo) return (await loadMock()).createInvite()
  const response = await apiFetch('/pairs/invites', { method: 'POST' })
  if (!response.ok) throw await toApiError(response)
  return response.json()
}

/** 8-2 이메일 초대. 가입 전인 사람에게도 메일이 감. 링크는 메일로만 가고 응답엔 없음 (invite_url null, 12/21) */
export async function createEmailInvite(email: string): Promise<Pick<CreatedInvite, 'pair_id'>> {
  if (isChallengeDemo) return (await loadMock()).createEmailInvite(email)
  const response = await apiFetch('/pairs/invites', { method: 'POST', body: JSON.stringify({ email }) })
  if (!response.ok) throw await toApiError(response)
  return response.json()
}

/** 받은 초대 : 공유 링크(/invite/코드)는 code, 메일 링크(/invite#t=토큰)는 token, 내 계정에 연결된 초대는 pairId */
export type ReceivedInvite = { code: string } | { token: string } | { pairId: number }

export interface LinkedInvite extends InvitePreview {
  pair_id: number
}

/** 8-4c 메일로 받은 초대를 내 계정에 연결 → 탭을 닫거나 다시 로그인해도 listReceivedInvites에 남음 */
export async function claimInvite(token: string): Promise<void> {
  if (isChallengeDemo) return (await loadMock()).claimInvite(token)
  const response = await apiFetch('/pairs/invites/claim', { method: 'POST', body: JSON.stringify({ token }) })
  if (!response.ok) throw await toApiError(response)
}

/** 8-5b 내 계정으로 받은 수락 전 초대 */
export async function listReceivedInvites(signal?: AbortSignal): Promise<LinkedInvite[]> {
  if (isChallengeDemo) return (await loadMock()).listReceivedInvites()
  const response = await apiFetch('/pairs/invites/received', { signal })
  if (!response.ok) throw await toApiError(response)
  const payload: { items: LinkedInvite[] } = await response.json()
  return payload.items
}

/** 8-3 초대 미리보기 (링크를 연 사람), 메일 링크는 8-3b, 연결된 초대는 8-5b에서 찾음. 토큰은 주소에 안 남게 본문으로 보냄 */
export async function readInvite(invite: ReceivedInvite, signal: AbortSignal): Promise<InvitePreview> {
  if ('pairId' in invite) {
    const linked = (await listReceivedInvites(signal)).find((item) => item.pair_id === invite.pairId)
    if (!linked) throw new ApiError(404, '초대를 찾을 수 없어요.')
    return linked
  }
  if (isChallengeDemo) return (await loadMock()).readInvite(invite)
  const response =
    'token' in invite
      ? await apiFetch('/pairs/invites/preview', { method: 'POST', body: JSON.stringify(invite), signal })
      : await apiFetch('/pairs/invites/' + encodeURIComponent(invite.code), { signal })
  if (!response.ok) throw await toApiError(response)
  return response.json()
}

/** 8-4 초대 수락 → 새 짝꿍, 메일 링크는 8-4b, 연결된 초대는 8-4d */
export async function acceptInvite(invite: ReceivedInvite): Promise<{ pair_id: number; partner: PairPartner }> {
  if (isChallengeDemo) return (await loadMock()).acceptInvite(invite)
  const response =
    'token' in invite
      ? await apiFetch('/pairs/invites/accept', { method: 'POST', body: JSON.stringify(invite) })
      : 'pairId' in invite
        ? await apiFetch('/pairs/invites/received/' + invite.pairId + '/accept', { method: 'POST' })
        : await apiFetch('/pairs/invites/' + encodeURIComponent(invite.code) + '/accept', { method: 'POST' })
  if (!response.ok) throw await toApiError(response)
  return response.json()
}

/**
 * 수락을 다시 눌러도 결과가 같은 실패인지 (4주차 멘토링 13번, 연타 막기)
 * 404 없는 초대, 409 이미 사용, 410 만료, 400 내 초대 → 버튼을 잠금. 네트워크(0), 429, 5xx는 다시 누를 수 있게 둠
 */
export function isFinalAcceptError(problem: unknown): boolean {
  return problem instanceof ApiError && [400, 404, 409, 410].includes(problem.status)
}

/** 8-5 내 짝꿍(ACCEPTED) 또는 보낸 초대(PENDING) */
export async function listPairs(status: 'ACCEPTED' | 'PENDING', signal: AbortSignal): Promise<Pair[]> {
  if (isChallengeDemo) return (await loadMock()).listPairs(status)
  const response = await apiFetch('/pairs?status=' + status, { signal })
  if (!response.ok) throw await toApiError(response)
  const payload: { items: Pair[] } = await response.json()
  return payload.items
}

/** 8-6 보낸 초대 취소(PENDING), 짝꿍 끊기(ACCEPTED). 화면에서 본 상태를 같이 보내서
 *  그사이 상대가 수락했으면 409 PAIR_STATUS_CHANGED로 끊지 않음 (#306, #335) */
export async function endPair(pairId: number, expectedStatus: 'PENDING' | 'ACCEPTED'): Promise<void> {
  if (isChallengeDemo) return (await loadMock()).endPair(pairId, expectedStatus)
  const response = await apiFetch('/pairs/' + pairId + '/end', {
    method: 'POST',
    body: JSON.stringify({ expected_status: expectedStatus }),
  })
  if (!response.ok) throw await toApiError(response)
}

/** 8-6 409 : 화면에서 본 상태와 지금 상태가 다름 → 목록을 다시 불러와야 함 */
export function isPairStatusChanged(problem: unknown): boolean {
  return problem instanceof ApiError && problem.code === 'PAIR_STATUS_CHANGED'
}
