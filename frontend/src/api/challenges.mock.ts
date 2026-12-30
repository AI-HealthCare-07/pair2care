import { dateInSeoul, type Challenge, type ChallengeCreateBody, type PastChallenge, type ChallengeProgress, type ChallengeTemplate, type NextChallenge, type Weekday } from './challenges'
import type { CrisisNotice } from './crisisNotice'
import { ApiError } from './client'
import { partnerNickname } from './pairs.mock'
import { WEEKDAYS, weekStartOf, weekdayOf } from '../challenges/progress'
import { recordWeeks } from '../challenges/record'

const demoChallenges: Challenge[] = [
  { id: 1, title: '점심 후 10분 걷기', challenge_template_id: 1, status: 'ACTIVE', my_status: 'JOINED', this_week: { checked: 2, target: 3 }, checked_today: false, decision_required: false, mode: 'SOLO', total_checked: 9, streak_weeks: 2 },
  { id: 2, title: '물 6잔 마시기', challenge_template_id: 2, status: 'ACTIVE', my_status: 'JOINED', this_week: { checked: 3, target: 7 }, checked_today: false, decision_required: false, mode: 'SOLO', total_checked: 15, streak_weeks: 0 },
  { id: 3, title: '단 음료 대신 아메리카노', challenge_template_id: null, status: 'ACTIVE', my_status: 'JOINED', this_week: { checked: 1, target: 3 }, checked_today: false, decision_required: false, mode: 'SOLO', total_checked: 4, streak_weeks: 1 },
  { id: 4, title: '저녁 먹고 같이 걷기', challenge_template_id: 1, status: 'ACTIVE', my_status: 'JOINED', this_week: { checked: 1, target: 3 }, checked_today: false, decision_required: false, mode: 'PAIR', total_checked: 6, streak_weeks: 1 },
  // 5번은 3주 전에 직접 끝낸 챌린지 (8-8 end, #354). 3번은 지난주에 기간이 다 됨 → 둘 다 지난 챌린지
  { id: 5, title: '5분 스트레칭', challenge_template_id: 4, status: 'ENDED', my_status: 'JOINED', this_week: { checked: 0, target: 5 }, checked_today: false, decision_required: false, mode: 'SOLO', total_checked: 7, streak_weeks: 0 },
  // 6번은 기간이 다 됨(6주 전), 7번은 종료일 없이 직접 끝냄 → 지난 챌린지가 3개 넘어 "모두 보기"가 보임
  { id: 6, title: '30분 운동하기', challenge_template_id: 3, status: 'ACTIVE', my_status: 'JOINED', this_week: { checked: 0, target: 3 }, checked_today: false, decision_required: false, mode: 'SOLO', total_checked: 0, streak_weeks: 0 },
  { id: 7, title: '술 없는 날', challenge_template_id: 5, status: 'ENDED', my_status: 'JOINED', this_week: { checked: 0, target: 4 }, checked_today: false, decision_required: false, mode: 'SOLO', total_checked: 0, streak_weeks: 0 },
  // 8번은 짝꿍이 함께하자고 보낸 초대 (8-8 join, decline 체험, 12/17)
  { id: 8, title: '저녁 스트레칭 같이 해요', challenge_template_id: 4, status: 'ACTIVE', my_status: 'INVITED', this_week: { checked: 0, target: 3 }, checked_today: false, decision_required: false, mode: 'PAIR', total_checked: 0, streak_weeks: 0 },
]

// 짝꿍 챌린지의 상대 (8-9 participants 중 내가 아닌 사람). 짝꿍에게는 닉네임과 체크한 요일만 보임 (REQ-PAIR-003)
const partners: Record<number, { userId: number; nickname: string; target: number; checkedDays: Weekday[] }[]> = {
  4: [{ userId: 7, nickname: '현영', target: 2, checkedDays: ['MON'] }],
  8: [{ userId: 7, nickname: '현영', target: 3, checkedDays: [] }],
}

/** 8-9 view=ACTIVE : 끝내지 않았고 종료일이 오늘 이후인 것 (#354) */
export function listChallenges(): Challenge[] {
  const monday = weekStartOf(dateInSeoul())
  return demoChallenges
    .filter((challenge) => !isPast(challenge))
    .filter((challenge) => challenge.my_status !== 'LEFT')
    .map((challenge) => {
      // 상세 기록과 같은 계산, 이번 주는 빼고 (#354)
      const detail = readChallenge(challenge.id)
      const weeks = recordWeeks(detail.startsOn, detail.endsOn, detail.myChecks, detail.timesPerWeek, dateInSeoul()).filter((week) => week.weekStart !== monday)
      const others = (partners[challenge.id] ?? []).map(({ nickname }) => ({ nickname, status: 'JOINED' as const }))
      return { ...challenge, partners: others, total_weeks: weeks.length, achieved_weeks: weeks.filter((week) => week.isMet).length }
    })
}

/** 8-9 view=PAST : 실제로 끝난 날 늦은 것 먼저 (#354) */
export function listPastChallenges(): PastChallenge[] {
  const endDay = (item: PastChallenge) => (item.ended_at ? item.ended_at.slice(0, 10) : (item.ends_on ?? ''))
  return demoChallenges
    .filter(isPast)
    .map((challenge): PastChallenge => {
      const { startsOn, endsOn } = createdPeriods[challenge.id] ?? demoPeriod(challenge.id)
      const early = challenge.status === 'ENDED'
      const detail = readChallenge(challenge.id)
      // 상세 기록과 같은 계산으로 (누적, 목표 채운 주가 목록과 상세에서 같게)
      const weeks = recordWeeks(detail.startsOn, detail.endsOn, detail.myChecks, detail.timesPerWeek, dateInSeoul())
      return {
        id: challenge.id,
        title: challenge.title,
        challenge_template_id: challenge.challenge_template_id,
        mode: challenge.mode,
        starts_on: startsOn,
        ends_on: endsOn,
        ended_at: early ? `${endedOn[challenge.id] ?? demoEndedOn()}T20:30:00+09:00` : null,
        end_type: early ? 'EARLY' : 'PERIOD_OVER',
        total_checked: detail.myChecks.length,
        streak_weeks: challenge.streak_weeks ?? 0,
        total_weeks: weeks.length,
        achieved_weeks: weeks.filter((week) => week.isMet).length,
      }
    })
    .sort((first, second) => endDay(second).localeCompare(endDay(first)))
}

function isPast(challenge: Challenge): boolean {
  const { endsOn } = createdPeriods[challenge.id] ?? demoPeriod(challenge.id)
  return challenge.status === 'ENDED' || (endsOn !== null && dateInSeoul() > endsOn)
}

function findChallenge(id: number): Challenge {
  const challenge = demoChallenges.find((item) => item.id === id)
  if (!challenge) throw new ApiError(404, '챌린지를 찾을 수 없어요.')
  return challenge
}

// 가짜 모드에서 새로 만든 챌린지는 고른 기간 그대로, 기록 없이 시작 (CodeRabbit #353)
const createdPeriods: Record<number, { startsOn: string; endsOn: string | null }> = {}

// 상세 기간, 기록 데모 : 3주 전 월요일에 시작, 4주짜리. 3번은 지난주에 끝난 챌린지
function demoPeriod(id: number): { startsOn: string; endsOn: string | null } {
  const monday = weekStartOf(dateInSeoul())
  const shift = (date: string, days: number) => new Date(Date.parse(date + 'T00:00:00Z') + days * 86_400_000).toISOString().slice(0, 10)
  if (id === 3) return { startsOn: shift(monday, -28), endsOn: shift(monday, -1) }
  if (id === 6) return { startsOn: shift(monday, -70), endsOn: shift(monday, -43) }
  if (id === 7) return { startsOn: shift(monday, -49), endsOn: null }
  if (id === 5) return { startsOn: shift(monday, -35), endsOn: shift(monday, 20) } // 직접 끝냄 : 종료 예정일은 그대로 (#354)
  if (id === 2) return { startsOn: shift(monday, -14), endsOn: null }
  return { startsOn: shift(monday, -21), endsOn: shift(monday, 6) }
}

/** 5번(직접 끝낸 것)을 끝낸 날 : 3주 전 수요일 */
function demoEndedOn(): string {
  return new Date(Date.parse(weekStartOf(dateInSeoul()) + 'T00:00:00Z') - 19 * 86_400_000).toISOString().slice(0, 10)
}

/** 지난 주들은 목표 근처로 채우고, 이번 주는 목록의 this_week, checked_today와 맞춤 */
function demoChecks(challenge: Challenge, startsOn: string): string[] {
  const monday = weekStartOf(dateInSeoul())
  const at = (date: string, days: number) => new Date(Date.parse(date + 'T00:00:00Z') + days * 86_400_000).toISOString().slice(0, 10)
  const past: string[] = []
  for (let week = Date.parse(startsOn + 'T00:00:00Z'); week < Date.parse(monday + 'T00:00:00Z'); week += 7 * 86_400_000) {
    const start = new Date(week).toISOString().slice(0, 10)
    const count = Math.max(0, challenge.this_week.target - (past.length % 2)) // 주마다 목표, 목표-1 번갈아
    for (let i = 0; i < count; i += 1) past.push(at(start, (i * 2) % 7))
  }
  const thisWeek = myCheckedDays(challenge).map((day) => at(monday, WEEKDAYS.indexOf(day)))
  return [...past, ...thisWeek]
}

export function readChallenge(id: number) {
  const challenge = findChallenge(id)
  const created = createdPeriods[id]
  const period = created ?? demoPeriod(id)
  const startsOn = period.startsOn
  const endsOn = challenge.status === 'ENDED' ? (endedOn[id] ?? demoEndedOn()) : period.endsOn // 직접 끝낸 것은 끝낸 날까지 (서버 ended_at과 같게)
  const isOver = challenge.status === 'ENDED' || (endsOn !== null && dateInSeoul() > endsOn)
  return {
    id,
    title: challenge.title,
    mode: challenge.mode ?? 'SOLO',
    templateId: challenge.challenge_template_id ?? null,
    timesPerWeek: challenge.this_week.target,
    canCheck: !challenge.decision_required && !isOver && challenge.my_status === 'JOINED',
    canUndo: !isOver && challenge.my_status === 'JOINED',
    myStatus: challenge.my_status,
    decisionRequired: challenge.decision_required,
    checkedToday: challenge.checked_today,
    startsOn,
    endsOn,
    isOver,
    partners: (partners[id] ?? []).map((partner) => partner.nickname),
    members: (partners[id] ?? []).map(({ userId, nickname }) => ({ userId, nickname })),
    hasOthers: Boolean(partners[id]),
    isOwner: true,
    // 끝난 챌린지는 마지막 날까지만, 체험 모드 날짜별 체크, 취소도 반영 (#353)
    myChecks: withDateChecks(id, created ? [] : demoChecks(challenge, startsOn)).filter((day) => endsOn === null || day <= endsOn),
  }
}

// 체험 모드에서 직접 끝낸 날 (8-8 end)
const endedOn: Record<number, string> = {}

/** 8-8 end : 서버와 같은 순서로 거절 (호스트 확인은 체험 모드에선 늘 나) */
export function endChallenge(id: number) {
  const challenge = findChallenge(id)
  if (isPast(challenge)) throw new ApiError(409, '이미 끝난 챌린지예요.')
  if (partners[id]) throw new ApiError(409, '함께하는 분이 있어서 끝낼 수 없어요.')
  challenge.status = 'ENDED'
  endedOn[id] = dateInSeoul()
  return readChallenge(id)
}

/** 8-8 join, decline : 체험 모드는 초대 상태만 바꿈 */
export function joinChallenge(id: number) {
  const challenge = findChallenge(id)
  if (challenge.my_status !== 'INVITED') throw new ApiError(409, '이미 참여 중인 챌린지예요.')
  challenge.my_status = 'JOINED'
  return readChallenge(id)
}

export function declineChallenge(id: number) {
  const challenge = findChallenge(id)
  if (challenge.my_status !== 'INVITED') throw new ApiError(404, '챌린지를 찾을 수 없어요.')
  challenge.my_status = 'LEFT'
}

/** 8-8 leave : 서버와 같은 순서로 거절 */
export function leaveChallenge(id: number, newOwnerUserId?: number) {
  const challenge = findChallenge(id)
  if (challenge.my_status === 'LEFT') throw new ApiError(404, '챌린지를 찾을 수 없어요.')
  if (challenge.my_status === 'INVITED') throw new ApiError(409, '아직 수락하지 않은 초대예요. 거절하기를 써 주세요.')
  if (isPast(challenge)) throw new ApiError(409, '이미 끝난 챌린지예요.')
  if (!partners[id]) throw new ApiError(409, '함께하는 분이 없어서 나갈 수 없어요. 챌린지 끝내기를 써 주세요.')
  if (challenge.mode === 'GROUP' && newOwnerUserId !== undefined && !partners[id].some(({ userId }) => userId === newOwnerUserId))
    throw new ApiError(409, '새 호스트는 함께 참여 중인 분 중에서 골라 주세요.')
  challenge.my_status = 'LEFT'
}

/** 8-8 continue-solo : 짝꿍 없이 혼자 계속 */
export function continueSolo(id: number) {
  const challenge = findChallenge(id)
  if (!challenge.decision_required) throw new ApiError(409, '혼자 계속할 수 있는 상태가 아니에요.')
  challenge.decision_required = false
  challenge.mode = 'SOLO'
  delete partners[id]
  return readChallenge(id)
}

/** 8-8 DELETE : 같이 하는 사람이 없고 체크가 0개일 때만 */
export function deleteChallenge(id: number) {
  findChallenge(id)
  if (partners[id]) throw new ApiError(409, '함께하는 분이 있어서 지울 수 없어요.')
  if (readChallenge(id).myChecks.length > 0) throw new ApiError(409, '기록이 있는 챌린지는 지울 수 없어요. 끝내기를 써 주세요.')
  demoChallenges.splice(demoChallenges.findIndex((item) => item.id === id), 1)
}

// 체험 모드도 요청 날짜별로 기록을 남김 (지희 #353). 오늘이 아닌 날(자정 넘어 온 어제 요청 등)도 그 날짜로
const addedChecks: Record<number, Set<string>> = {}
const removedChecks: Record<number, Set<string>> = {}
const setOf = (store: Record<number, Set<string>>, id: number) => (store[id] ??= new Set())

/** 기본 데모 기록 + 날짜별로 체크, 취소한 것 */
function withDateChecks(id: number, base: string[]): string[] {
  const removed = setOf(removedChecks, id)
  return [...new Set([...base.filter((day) => !removed.has(day)), ...setOf(addedChecks, id)])].sort()
}

export function checkChallenge(id: number, day = dateInSeoul()) {
  const challenge = findChallenge(id)
  const before = readChallenge(id).myChecks.includes(day)
  setOf(addedChecks, id).add(day)
  setOf(removedChecks, id).delete(day)
  if (!before) {
    if (weekStartOf(day) === weekStartOf(dateInSeoul())) challenge.this_week = { ...challenge.this_week, checked: challenge.this_week.checked + 1 }
    challenge.total_checked = (challenge.total_checked ?? 0) + 1 // 실제로 체크가 바뀔 때만 누적도 (#258 CodeRabbit)
  }
  if (day === dateInSeoul()) challenge.checked_today = true
  return challenge.this_week
}

export function undoChallengeCheck(id: number, day = dateInSeoul()) {
  const challenge = findChallenge(id)
  const before = readChallenge(id).myChecks.includes(day)
  setOf(addedChecks, id).delete(day)
  setOf(removedChecks, id).add(day)
  if (before) {
    if (weekStartOf(day) === weekStartOf(dateInSeoul())) challenge.this_week = { ...challenge.this_week, checked: Math.max(0, challenge.this_week.checked - 1) }
    challenge.total_checked = Math.max(0, (challenge.total_checked ?? 0) - 1)
  }
  if (day === dateInSeoul()) challenge.checked_today = false
}

export function readNextChallenge(): NextChallenge | null {
  const remaining = (item: Challenge) => item.this_week.target - item.this_week.checked
  const [next] = demoChallenges.filter((item) => !isPast(item) && item.my_status === 'JOINED' && !item.checked_today && remaining(item) > 0)
    .sort((first, second) => remaining(first) - remaining(second) || first.id - second.id)
  if (!next) return null
  return {
    challenge_id: next.id,
    message: next.id === 3 ? '다음 음료는 무가당으로 골라볼까요?' : `오늘은 ‘${next.title}’을 해볼까요?`,
    source_title: null,
    source_url: null,
  }
}

// 백엔드 scripts/seed_challenge_templates.py와 같은 7종
const demoTemplates: ChallengeTemplate[] = [
  { id: 1, title: '10분 걷기', category: 'WALK', default_times_per_week: 3 },
  { id: 2, title: '물 6잔 마시기', category: 'WATER', default_times_per_week: 5 },
  { id: 3, title: '30분 운동하기', category: 'EXERCISE', default_times_per_week: 3 },
  { id: 4, title: '5분 스트레칭', category: 'STRETCH', default_times_per_week: 5 },
  { id: 5, title: '술 없는 날', category: 'LESS_ALCOHOL', default_times_per_week: 4 },
  { id: 6, title: '체중 재기', category: 'WEIGHT', default_times_per_week: 2 },
  { id: 7, title: '금연', category: 'NO_SMOKING', default_times_per_week: 7 },
]

export function listChallengeTemplates(): ChallengeTemplate[] {
  return demoTemplates.map((template) => ({ ...template }))
}

// 가짜 모드에서 109 안내를 볼 수 있게 서버 키워드 몇 개만 (진짜 검사는 서버 crisis_notice.py)
const DEMO_CRISIS_WORDS = ['자살', '자해', '죽고싶']
const DEMO_CRISIS_NOTICE: CrisisNotice = {
  title: '혹시 마음이 힘드신가요?',
  message: '혹시 힘든 마음이 있다면 자살예방 상담전화 109에 전화해 보세요. 24시간 이야기를 들어 드려요.',
  phone: '109',
}

export function createChallenge(body: ChallengeCreateBody): { id: number; crisisNotice: CrisisNotice | null } {
  const template = demoTemplates.find((item) => item.id === body.challenge_template_id)
  const id = Math.max(0, ...demoChallenges.map((item) => item.id)) + 1
  demoChallenges.push({
    id,
    title: body.title ?? template?.title ?? '새 챌린지',
    challenge_template_id: template?.id ?? null,
    status: 'ACTIVE',
    my_status: 'JOINED',
    this_week: { checked: 0, target: body.times_per_week },
    checked_today: false,
    decision_required: false,
    mode: body.mode,
    total_checked: 0,
    streak_weeks: 0,
  })
  // shortcut: 가짜 모드는 초대받은 짝꿍이 바로 함께하는 것으로 둠 (실서버는 상대가 8-8 join 해야 JOINED). 수락 대기 화면은 API 나온 뒤
  const invited = body.invite_user_ids.flatMap((userId) => {
    const nickname = partnerNickname(userId)
    return nickname ? [{ userId, nickname }] : []
  })
  createdPeriods[id] = { startsOn: body.starts_on, endsOn: body.ends_on }
  if (invited.length > 0) partners[id] = invited.map((partner) => ({ ...partner, target: body.times_per_week, checkedDays: [] }))
  const compact = (body.title ?? '').replace(/\s/g, '')
  return { id, crisisNotice: DEMO_CRISIS_WORDS.some((word) => compact.includes(word)) ? DEMO_CRISIS_NOTICE : null }
}

/** 내 이번 주 체크 요일 : 가짜 데이터엔 횟수만 있어서 요일은 만들어 냄. 칸 수는 목록과 같은 this_week.checked를 그대로 씀
 *  shortcut: 오늘 말고 체크한 날은 오늘 앞 요일부터, 모자라면 뒤 요일로 채움 (월요일에도 목록 횟수와 칸이 같게, #283 CodeRabbit) */
function myCheckedDays(challenge: Challenge): Weekday[] {
  const today = weekdayOf(dateInSeoul())
  const at = WEEKDAYS.indexOf(today)
  const others = [...WEEKDAYS.slice(0, at), ...WEEKDAYS.slice(at + 1)]
  const count = Math.max(0, challenge.this_week.checked - (challenge.checked_today ? 1 : 0))
  const days = [...others.slice(0, count), ...(challenge.checked_today ? [today] : [])]
  return WEEKDAYS.filter((day) => days.includes(day))
}

export function readChallengeProgress(id: number, weekStart: string): ChallengeProgress {
  const challenge = findChallenge(id)
  const meDays = myCheckedDays(challenge)
  const members = [{ nickname: '데모', is_me: true, filled: Math.min(challenge.this_week.checked, challenge.this_week.target), target: challenge.this_week.target, checked_days: meDays }]
  for (const partner of partners[id] ?? []) members.push({ nickname: partner.nickname, is_me: false, filled: Math.min(partner.checkedDays.length, partner.target), target: partner.target, checked_days: [...partner.checkedDays] })
  return {
    week_start: weekStart,
    filled: members.reduce((sum, member) => sum + member.filled, 0),
    total: members.reduce((sum, member) => sum + member.target, 0),
    members,
  }
}
