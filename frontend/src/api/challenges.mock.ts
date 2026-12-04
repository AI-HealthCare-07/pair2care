import type { Challenge, ChallengeCreateBody, ChallengeTemplate, NextChallenge } from './challenges'
import type { CrisisNotice } from './crisisNotice'
import { ApiError } from './client'

const demoChallenges: Challenge[] = [
  { id: 1, title: '점심 후 10분 걷기', challenge_template_id: 1, status: 'ACTIVE', my_status: 'JOINED', this_week: { checked: 2, target: 3 }, checked_today: false, decision_required: false, mode: 'SOLO', total_checked: 9, streak_weeks: 2 },
  { id: 2, title: '물 6잔 마시기', challenge_template_id: 2, status: 'ACTIVE', my_status: 'JOINED', this_week: { checked: 3, target: 7 }, checked_today: false, decision_required: false, mode: 'SOLO', total_checked: 15, streak_weeks: 0 },
  { id: 3, title: '단 음료 대신 아메리카노', challenge_template_id: null, status: 'ACTIVE', my_status: 'JOINED', this_week: { checked: 1, target: 3 }, checked_today: false, decision_required: false, mode: 'SOLO', total_checked: 4, streak_weeks: 1 },
]

export function listChallenges(): Challenge[] {
  return demoChallenges.map((challenge) => ({ ...challenge }))
}

function findChallenge(id: number): Challenge {
  const challenge = demoChallenges.find((item) => item.id === id)
  if (!challenge) throw new ApiError(404, '챌린지를 찾을 수 없어요.')
  return challenge
}

export function readChallenge(id: number) {
  const challenge = findChallenge(id)
  return {
    id,
    title: challenge.title,
    timesPerWeek: challenge.this_week.target,
    canCheck: !challenge.decision_required,
    checkedToday: challenge.checked_today,
  }
}

export function checkChallenge(id: number) {
  const challenge = findChallenge(id)
  if (!challenge.checked_today) {
    challenge.checked_today = true
    challenge.this_week = { ...challenge.this_week, checked: challenge.this_week.checked + 1 }
    challenge.total_checked = (challenge.total_checked ?? 0) + 1 // 실제로 체크가 바뀔 때만 누적도 (#258 CodeRabbit)
  }
  return challenge.this_week
}

export function undoChallengeCheck(id: number) {
  const challenge = findChallenge(id)
  if (challenge.checked_today) {
    challenge.checked_today = false
    challenge.this_week = { ...challenge.this_week, checked: Math.max(0, challenge.this_week.checked - 1) }
    challenge.total_checked = Math.max(0, (challenge.total_checked ?? 0) - 1)
  }
}

export function readNextChallenge(): NextChallenge | null {
  const remaining = (item: Challenge) => item.this_week.target - item.this_week.checked
  const [next] = demoChallenges.filter((item) => !item.checked_today && remaining(item) > 0)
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
  const compact = (body.title ?? '').replace(/\s/g, '')
  return { id, crisisNotice: DEMO_CRISIS_WORDS.some((word) => compact.includes(word)) ? DEMO_CRISIS_NOTICE : null }
}

