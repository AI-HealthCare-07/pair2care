import { apiFetch, toApiError } from './client'
import { readCrisisNotice, type CrisisNotice } from './crisisNotice'

export function dateInSeoul(offset = 0): string {
  const seoulDay = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul', year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(new Date())
  const value = (type: string) => Number(seoulDay.find((part) => part.type === type)?.value)
  return new Date(Date.UTC(value('year'), value('month') - 1, value('day') + offset)).toISOString().slice(0, 10)
}

export const isChallengeDemo = import.meta.env.VITE_USE_MOCK === 'true'

export interface Challenge {
  id: number
  title: string
  status: 'ACTIVE' | 'ENDED'
  my_status: 'JOINED' | 'INVITED' | 'LEFT'
  this_week: { checked: number; target: number }
  checked_today: boolean
  decision_required: boolean
  // 8-9 목록에 같이 오는 값 (S-13 챌린지 목록에서 씀). 가짜 데이터나 예전 응답엔 없을 수 있어 선택
  challenge_template_id?: number | null // 기본 습관(8-1)으로 만들었으면 그 id, 직접 만들었으면 null (12/4)
  mode?: 'SOLO' | 'PAIR' | 'GROUP'
  /** 8-9 나를 뺀 참여 중, 초대 중인 사람 (12/30). 예전 서버 응답엔 없음 */
  partners?: { nickname: string; status: 'JOINED' | 'INVITED' }[]
  starts_on?: string
  total_checked?: number
  streak_weeks?: number
  // 8-9 view=ACTIVE : 이번 주 빼고 지난주까지 참여한 주, 그중 목표 채운 주 (#354, 서버 전엔 없음)
  total_weeks?: number
  achieved_weeks?: number
}

/** 8-1 기본 목록 category (11/19 확정 7종) */
export type ChallengeCategory = 'WALK' | 'WATER' | 'EXERCISE' | 'STRETCH' | 'LESS_ALCOHOL' | 'WEIGHT' | 'NO_SMOKING'

export interface ChallengeTemplate {
  id: number
  title: string
  category: ChallengeCategory
  default_times_per_week: number
}

/** 8-7 만들기 요청. 짝꿍 1명과 하면 PAIR, 2~3명과 하면 GROUP */
export interface ChallengeCreateBody {
  challenge_template_id: number | null
  title?: string
  times_per_week: number
  starts_on: string
  ends_on: string | null
  mode: 'SOLO' | 'PAIR' | 'GROUP'
  invite_user_ids: number[]
}

const loadMock = () => import('./challenges.mock')

async function listActive(signal: AbortSignal): Promise<Challenge[]> {
  if (isChallengeDemo) return (await loadMock()).listChallenges()
  const response = await apiFetch('/challenges?status=ACTIVE', { signal })
  if (!response.ok) throw await toApiError(response)
  const payload: { items: Challenge[] } = await response.json()
  return payload.items
}

/** 8-9 진행 중 : 내가 참여 중(JOINED)인 것만 (초대받은 것은 listChallengeInvites) */
export async function listChallenges(signal: AbortSignal): Promise<Challenge[]> {
  return (await listActive(signal)).filter(({ status, my_status }) => status === 'ACTIVE' && my_status === 'JOINED')
}

/** 8-9 초대받은 챌린지 : 짝꿍이 함께하자고 보낸 것(INVITED). 수락(8-8 join)하기 전엔 체크할 수 없음 (12/17) */
export async function listChallengeInvites(signal: AbortSignal): Promise<Challenge[]> {
  return (await listActive(signal)).filter(({ status, my_status }) => status === 'ACTIVE' && my_status === 'INVITED')
}

/** 8-9 view=PAST 항목 (12/10 초안 #354, 정할 것 35). 지난 챌린지엔 이번 주가 없음 */
export interface PastChallenge {
  id: number
  title: string
  challenge_template_id?: number | null
  mode?: 'SOLO' | 'PAIR' | 'GROUP'
  starts_on: string
  my_started_on?: string | null // 내 실제 참여 시작일 (시작일과 수락일 중 늦은 날, #354). 서버 전엔 없음
  ends_on: string | null
  ended_at: string | null // 8-8 end로 직접 끝낸 시각만, 기간이 다 된 건 null
  end_type: 'EARLY' | 'PERIOD_OVER'
  total_checked: number
  streak_weeks: number
  total_weeks: number // 참여 기간이 걸친 주(월~일) 수
  achieved_weeks: number // 그중 목표를 채운 주 수 (상세 "목표 채운 주"와 같은 기준)
}

/** 8-9 지난 챌린지 (실제로 끝난 날 늦은 것 먼저, 서버가 정렬). JOINED로 끝까지 한 것만 */
export async function listPastChallenges(signal: AbortSignal): Promise<PastChallenge[]> {
  if (isChallengeDemo) return (await loadMock()).listPastChallenges()
  const response = await apiFetch('/challenges?view=PAST', { signal })
  if (!response.ok) throw await toApiError(response)
  const payload: { items: PastChallenge[] } = await response.json()
  // shortcut: view를 모르는 예전 서버는 진행 중 목록을 그대로 줌 → end_type 없는 항목은 빼서 섞이지 않게. 서버 배포 뒤엔 그대로 둬도 무해
  return payload.items.filter((item) => item.end_type === 'EARLY' || item.end_type === 'PERIOD_OVER')
}

export async function listChallengeTemplates(signal: AbortSignal): Promise<ChallengeTemplate[]> {
  if (isChallengeDemo) return (await loadMock()).listChallengeTemplates()
  const response = await apiFetch('/challenge-templates', { signal })
  if (!response.ok) throw await toApiError(response)
  const payload: { items: ChallengeTemplate[] } = await response.json()
  return payload.items
}

/** 8-7 챌린지 만들기 → 만든 챌린지 id (응답은 8-9 상세와 같은 모양) */
/** 8-7 만들기. 직접 쓴 제목에 위기 표현이 있으면 SOLO는 만들고 109 안내를 같이 줌 (REQ-NFR-015, #274) */
export async function createChallenge(body: ChallengeCreateBody): Promise<{ id: number; crisisNotice: CrisisNotice | null }> {
  if (isChallengeDemo) return (await loadMock()).createChallenge(body)
  const response = await apiFetch('/challenges', { method: 'POST', body: JSON.stringify(body) })
  if (!response.ok) throw await toApiError(response)
  const created: { id: number } = await response.json()
  return { id: created.id, crisisNotice: readCrisisNotice(created) }
}

export async function readChallenge(id: number, signal: AbortSignal) {
  if (isChallengeDemo) return (await loadMock()).readChallenge(id)
  const response = await apiFetch('/challenges/' + id, { signal })
  if (!response.ok) throw await toApiError(response)
  return toChallengeDetail(await response.json())
}

// 8-9 상세 본문을 화면 값으로 (8-8 end 200도 같은 본문이라 같이 씀, #408)
function toChallengeDetail(challenge: {
    id: number; title: string; status: string; times_per_week: number; mode: string;
    challenge_template_id?: number | null; // 기본 습관 id, 직접 만든 거면 null (다시 도전하기용)
    starts_on: string; ends_on: string | null;
    my_started_on?: string | null; // 내 실제 참여 시작일 (#354, 서버 전엔 없음)
    ended_at?: string | null; // 8-8 end로 직접 끝낸 시각 (#354, 서버 전엔 없음)
    is_owner?: boolean; // 호스트인지 (12/14 초안, 서버 전엔 없음)
    participants: { user_id: number; is_me: boolean; status: string; times_per_week: number; nickname: string }[];
    my_checks: string[];
    decision_required?: boolean; // 1:1에서 짝꿍이 나가 "혼자 계속 / 끝내기"를 골라야 함 (8-8)
}) {
  const today = dateInSeoul()
  const me = challenge.participants.find((member) => member.is_me)
  const isOver = challenge.status !== 'ACTIVE' || (challenge.ends_on !== null && today > challenge.ends_on)
  const decisionRequired = challenge.decision_required ?? false
  return {
    id: challenge.id,
    title: challenge.title,
    mode: challenge.mode,
    templateId: challenge.challenge_template_id ?? null,
    timesPerWeek: me?.times_per_week ?? challenge.times_per_week, // 내 개인 목표 (8-8 PATCH /me), 없으면 챌린지 기본값
    // 종료일이 지나도 서버 상태는 ACTIVE로 남아 있어서(12/10 기준) 날짜로도 막음, 서버도 기간 밖 체크는 409
    // 새 체크 : 고르기 전엔 서버가 409로 막아서 버튼도 숨김 (8-8)
    canCheck: !isOver && me?.status === 'JOINED' && !decisionRequired,
    // 이미 한 체크 취소 : 고르는 중에도 서버가 받음 (8-8 "체크 취소는 허용", #514 CodeRabbit)
    canUndo: !isOver && me?.status === 'JOINED',
    myStatus: (me?.status ?? 'JOINED') as 'JOINED' | 'INVITED' | 'LEFT',
    decisionRequired,
    checkedToday: challenge.my_checks.includes(today),
    // 늦게 참여했으면 내 참여 시작일부터 (기간, 몇 일째, 주별 기록이 같은 기준, 지희 #362)
    startsOn: challenge.my_started_on ?? challenge.starts_on,
    // 직접 끝냈으면 끝낸 날(KST)을 마지막 날로 → 기간, 몇 일째, 주별 기록이 실제 참여 기간까지만 (#354 "실제 참여 기간")
    endsOn: challenge.ended_at ? new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul' }).format(new Date(challenge.ended_at)) : challenge.ends_on,
    isOver,
    partners: challenge.participants.filter((member) => !member.is_me && member.status === 'JOINED').map((member) => member.nickname),
    // 그룹 호스트가 나갈 때 넘길 후보 (8-8 leave)
    members: challenge.participants.filter((member) => !member.is_me && member.status === 'JOINED').map((member) => ({ userId: member.user_id, nickname: member.nickname })),
    // 나 말고 초대 중(INVITED)인 사람도 있으면 삭제는 막힘 (api.md 8-8 DELETE)
    hasOthers: challenge.participants.some((member) => !member.is_me && (member.status === 'JOINED' || member.status === 'INVITED')),
    // 필드가 없던 서버에선 같이 하는 사람이 없을 때 버튼을 보이고, 호스트가 아니면 서버가 403으로 막음
    isOwner: challenge.is_owner ?? true,
    myChecks: challenge.my_checks,
  }
}

/** 8-8 end : 호스트, 같이 하는 사람이 없을 때 끝냄. 기록은 지난 챌린지로 남음 (#408) */
export async function endChallenge(id: number) {
  if (isChallengeDemo) return (await loadMock()).endChallenge(id)
  const response = await apiFetch('/challenges/' + id + '/end', { method: 'POST' })
  if (!response.ok) throw await toApiError(response)
  return toChallengeDetail(await response.json())
}

/** 8-8 join : 초대 수락 (INVITED → JOINED). 200이 8-9 상세와 같은 본문 */
export async function joinChallenge(id: number) {
  if (isChallengeDemo) return (await loadMock()).joinChallenge(id)
  const response = await apiFetch('/challenges/' + id + '/join', { method: 'POST' })
  if (!response.ok) throw await toApiError(response)
  return toChallengeDetail(await response.json())
}

/** 8-8 decline : 초대 거절 (INVITED → LEFT). 204, 내 목록과 상세에서 사라짐 */
export async function declineChallenge(id: number) {
  if (isChallengeDemo) return (await loadMock()).declineChallenge(id)
  const response = await apiFetch('/challenges/' + id + '/decline', { method: 'POST' })
  if (!response.ok) throw await toApiError(response)
}

/** 8-8 leave : 나가기 (JOINED → LEFT). 204, 내 목록에서 사라짐. newOwnerUserId는 그룹 호스트가 고른 새 호스트 */
export async function leaveChallenge(id: number, newOwnerUserId?: number) {
  if (isChallengeDemo) return (await loadMock()).leaveChallenge(id, newOwnerUserId)
  const body = newOwnerUserId === undefined ? {} : { body: JSON.stringify({ new_owner_user_id: newOwnerUserId }) }
  const response = await apiFetch('/challenges/' + id + '/leave', { method: 'POST', ...body })
  if (!response.ok) throw await toApiError(response)
}

/** 8-8 continue-solo : 짝꿍이 나간 1:1을 혼자 계속 (pair_id = null). 200이 8-9 상세(mode SOLO) */
export async function continueSolo(id: number) {
  if (isChallengeDemo) return (await loadMock()).continueSolo(id)
  const response = await apiFetch('/challenges/' + id + '/continue-solo', { method: 'POST' })
  if (!response.ok) throw await toApiError(response)
  return toChallengeDetail(await response.json())
}

/** 8-8 DELETE : 잘못 만든 챌린지 지우기. 호스트, 같이 하는 사람 없음, 체크 0개일 때만 (12/14 초안) */
export async function deleteChallenge(id: number) {
  if (isChallengeDemo) return (await loadMock()).deleteChallenge(id)
  const response = await apiFetch('/challenges/' + id, { method: 'DELETE' })
  if (!response.ok) throw await toApiError(response)
}

export async function checkChallenge(id: number, day = dateInSeoul()) {
  if (isChallengeDemo) return (await loadMock()).checkChallenge(id, day)
  const response = await apiFetch('/challenges/' + id + '/checks', {
    method: 'POST',
    body: JSON.stringify({ checked_on: day }),
  })
  if (!response.ok) throw await toApiError(response)
  const payload: { this_week: Challenge['this_week'] } = await response.json()
  return payload.this_week
}

export async function undoChallengeCheck(id: number, day = dateInSeoul()) {
  if (isChallengeDemo) return (await loadMock()).undoChallengeCheck(id, day)
  const response = await apiFetch('/challenges/' + id + '/checks/' + day, { method: 'DELETE' })
  if (!response.ok) throw await toApiError(response)
}

export interface NextChallenge {
  challenge_id: number
  message: string
  source_title: string | null
  source_url: string | null
}

export async function readNextChallenge(signal: AbortSignal): Promise<NextChallenge | null> {
  if (isChallengeDemo) return (await loadMock()).readNextChallenge()
  const response = await apiFetch('/recommendations/challenges/next', { signal, cache: 'no-store' })
  if (!response.ok) throw await toApiError(response)
  return response.json()
}

export type Weekday = 'MON' | 'TUE' | 'WED' | 'THU' | 'FRI' | 'SAT' | 'SUN'

/** 8-11 함께 채운 칸 (S-15, S-17). SOLO도 같은 모양(멤버 1명). 짝꿍은 닉네임과 체크한 요일만 (REQ-PAIR-003) */
export interface ChallengeProgress {
  week_start: string
  filled: number
  total: number
  members: { nickname: string; is_me: boolean; filled: number; target: number; checked_days: Weekday[] }[]
}

export async function readChallengeProgress(id: number, weekStart: string, signal: AbortSignal): Promise<ChallengeProgress> {
  if (isChallengeDemo) return (await loadMock()).readChallengeProgress(id, weekStart)
  const response = await apiFetch(`/challenges/${id}/progress?week_start=${weekStart}`, { signal })
  if (!response.ok) throw await toApiError(response)
  return response.json()
}
