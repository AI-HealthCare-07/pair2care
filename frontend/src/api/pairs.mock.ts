// 가짜 모드 짝꿍 데이터 (api.md 8-2~8-6). 새로고침하면 처음으로 돌아감
// 시연용 초대 링크 : /invite/demo (받을 수 있음), /invite/used (이미 쓴 초대), /invite/expired (만료)
// 메일 링크 : /invite#t=demo (받을 수 있음). 이메일 초대 거절 응답 : 내 이메일(users.ts MOCK_ME)이면 409
import { ApiError } from './client'
import type { CreatedInvite, InvitePreview, LinkedInvite, Pair, PairPartner, ReceivedInvite } from './pairs'

const DAY = 24 * 60 * 60 * 1000
const iso = (time: number) => new Date(time).toISOString()

const pairs: Pair[] = [
  { pair_id: 1, status: 'ACCEPTED', partner: { user_id: 7, nickname: '현영' }, created_at: iso(Date.now() - 9 * DAY), accepted_at: iso(Date.now() - 8 * DAY) },
]
const invites: Record<string, { requester: PairPartner; status: InvitePreview['status']; createdAt: number }> = {
  demo: { requester: { user_id: 8, nickname: '민준' }, status: 'PENDING', createdAt: Date.now() - DAY },
  used: { requester: { user_id: 9, nickname: '성은' }, status: 'ACCEPTED', createdAt: Date.now() - 2 * DAY },
  expired: { requester: { user_id: 10, nickname: '지희' }, status: 'EXPIRED', createdAt: Date.now() - 8 * DAY },
}

const inviteUrl = (code: string) => `${window.location.origin}/invite/${code}`
const ME: PairPartner = { user_id: 1, nickname: '데모' } // users.ts MOCK_ME
const codeOfPair: Record<number, string> = {} // 내가 만든 초대 : pair_id → 코드 (취소하면 미리보기도 ENDED로)

export function partnerNickname(userId: number): string | null {
  return pairs.find((pair) => pair.status === 'ACCEPTED' && pair.partner?.user_id === userId)?.partner?.nickname ?? null
}

function checkInviteLimit() {
  if (pairs.filter((pair) => pair.status === 'PENDING').length >= 5)
    throw new ApiError(409, '보낸 초대가 많아요. 안 쓰는 초대를 먼저 취소해 주세요.')
}

export function createEmailInvite(email: string): Pick<CreatedInvite, 'pair_id'> {
  if (email.toLowerCase() === 'demo@example.com') throw new ApiError(409, '내 이메일로는 초대할 수 없어요.')
  checkInviteLimit()
  const pair_id = Math.max(0, ...pairs.map((pair) => pair.pair_id)) + 1
  const created_at = iso(Date.now())
  pairs.push({ pair_id, status: 'PENDING', partner: null, invite_url: null, created_at })
  return { pair_id }
}

export function createInvite(): CreatedInvite {
  checkInviteLimit()
  const code = crypto.randomUUID().replace(/-/g, '')
  const pair_id = Math.max(0, ...pairs.map((pair) => pair.pair_id)) + 1
  const created_at = iso(Date.now())
  pairs.push({ pair_id, status: 'PENDING', partner: null, invite_url: inviteUrl(code), created_at })
  // 만든 링크를 같은 탭에서 열어도 미리보기가 되게 같은 초대 목록에 넣음 (#283 CodeRabbit). 열면 "내가 보낸 초대" 안내가 뜸
  invites[code] = { requester: ME, status: 'PENDING', createdAt: Date.now() }
  codeOfPair[pair_id] = code
  return { pair_id, invite_code: code, invite_url: inviteUrl(code), status: 'PENDING', created_at }
}

// 내 계정에 연결된 초대 : pair_id → 초대 키
const linked = new Map<number, string>()

const findInvite = (received: ReceivedInvite) =>
  invites['token' in received ? received.token : 'code' in received ? received.code : (linked.get(received.pairId) ?? '')]

export function claimInvite(token: string): void {
  if (invites[token]?.status !== 'PENDING') throw new ApiError(404, '초대를 찾을 수 없어요.')
  if (![...linked.values()].includes(token)) linked.set(100 + linked.size, token)
}

export function listReceivedInvites(): LinkedInvite[] {
  return [...linked].filter(([, key]) => invites[key].status === 'PENDING').map(([pair_id, key]) => ({ pair_id, ...readInvite({ token: key }) }))
}

export function readInvite(received: ReceivedInvite): InvitePreview {
  const invite = findInvite(received)
  if (!invite) throw new ApiError(404, '초대를 찾을 수 없어요.')
  return { requester_nickname: invite.requester.nickname, status: invite.status, expires_at: iso(invite.createdAt + 7 * DAY) }
}

export function acceptInvite(received: ReceivedInvite): { pair_id: number; partner: PairPartner } {
  const invite = findInvite(received)
  if (!invite) throw new ApiError(404, '초대를 찾을 수 없어요.')
  if (invite.status === 'EXPIRED') throw new ApiError(410, '초대 링크가 만료됐어요. 새 링크를 받아 주세요.')
  if (invite.status !== 'PENDING') throw new ApiError(409, '이미 사용된 초대예요.')
  if (invite.requester.user_id === ME.user_id) throw new ApiError(400, '내가 보낸 초대는 수락할 수 없어요.')
  if (partnerNickname(invite.requester.user_id)) throw new ApiError(409, '이미 짝꿍이에요.')
  invite.status = 'ACCEPTED'
  const pair_id = Math.max(0, ...pairs.map((pair) => pair.pair_id)) + 1
  pairs.push({ pair_id, status: 'ACCEPTED', partner: invite.requester, created_at: iso(invite.createdAt), accepted_at: iso(Date.now()) })
  return { pair_id, partner: invite.requester }
}

export function listPairs(status: 'ACCEPTED' | 'PENDING'): Pair[] {
  return pairs.filter((pair) => pair.status === status).map((pair) => ({ ...pair }))
}

export function endPair(pairId: number, expectedStatus: 'PENDING' | 'ACCEPTED'): void {
  const pair = pairs.find((item) => item.pair_id === pairId && item.status !== 'ENDED')
  if (!pair) throw new ApiError(404, '짝꿍을 찾을 수 없어요.')
  if (pair.status !== expectedStatus)
    throw new ApiError(409, '그사이 짝꿍 상태가 바뀌었어요. 목록을 다시 불러와 주세요.', 'PAIR_STATUS_CHANGED')
  pair.status = 'ENDED'
  const code = codeOfPair[pairId]
  if (code && invites[code]) invites[code].status = 'ENDED'
}
