// frontend/src/challenges/challengeForm.ts
// S-13 챌린지 목록 한 줄 문구와 S-14 챌린지 만들기 폼 → 8-7 요청 (화면과 떼어 테스트하려고 순수 함수로 둠)
import type { Challenge, ChallengeCreateBody, ChallengeTemplate, PastChallenge } from '../api/challenges'

export const MIN_TIMES_PER_WEEK = 1
export const MAX_TIMES_PER_WEEK = 7
export const MAX_TITLE_LENGTH = 100
/** 나 포함 4명까지 (8-7 GROUP) */
export const MAX_PARTNERS = 3
export const TOO_MANY_PARTNERS = `짝꿍은 ${MAX_PARTNERS}명까지 함께할 수 있어요.`

export interface ChallengeForm {
  templateId: number | null
  templateTitle: string
  /** 비우면 템플릿 제목을 씀 (8-7 "title 생략하면 템플릿 제목"). 직접 만들기면 꼭 써야 함 */
  title: string
  /** 직접 만들기 (12/16) : 습관 id 없이 이름만으로 만듦 */
  isCustom?: boolean
  timesPerWeek: number
  startsOn: string
  /** '' = 기한 없음 */
  endsOn: string
  /** 함께할 짝꿍들 (8-5 partner.user_id). 없으면 혼자(SOLO), 1명이면 PAIR, 2~3명이면 GROUP */
  partnerUserIds?: number[]
  /** 물 마시기 습관일 때만 : 하루 잔 수. 혼자 할 때 이름에만 넣고, 짝꿍과 하면 보내지 않음 (잔 수로 몸무게를 짐작할 수 있음) */
  waterCups?: number | null
}

export type ChallengeFormErrors = Partial<Record<'template' | 'title' | 'startsOn' | 'endsOn' | 'partner', string>>

const partnerIdsOf = (form: ChallengeForm) => form.partnerUserIds ?? []

/** 누르면 고르고 다시 누르면 풀림. 이미 3명이면 더 고르지 않고 그대로 (같은 배열) */
export function togglePartner(ids: number[], userId: number): number[] {
  if (ids.includes(userId)) return ids.filter((id) => id !== userId)
  return ids.length >= MAX_PARTNERS ? ids : [...ids, userId]
}

export function clampTimesPerWeek(value: number): number {
  return Math.min(MAX_TIMES_PER_WEEK, Math.max(MIN_TIMES_PER_WEEK, Math.round(value)))
}

/** 보내기 전에 막을 것만 (나머지는 서버 400 문구를 그대로 보여 줌). 날짜는 YYYY-MM-DD 문자열 비교 */
export function formErrors(form: ChallengeForm, today: string): ChallengeFormErrors {
  const errors: ChallengeFormErrors = {}
  if (form.templateId === null && !form.isCustom) errors.template = '어떤 습관으로 할지 골라 주세요.'
  if (form.isCustom && !form.title.trim()) errors.title = '챌린지 이름을 써 주세요.'
  if (form.title.trim().length > MAX_TITLE_LENGTH) errors.title = `제목은 ${MAX_TITLE_LENGTH}자까지 쓸 수 있어요.`
  if (!form.startsOn || form.startsOn < today) errors.startsOn = '시작 날짜는 오늘 이후로 선택해 주세요.' // 서버(8-7) 문구와 같게 (#258 현지 리뷰)
  if (form.endsOn && form.startsOn && form.endsOn < form.startsOn) errors.endsOn = '종료 날짜는 시작 날짜보다 빠를 수 없어요.'
  return errors
}

const WATER_LABEL = '물 마시기'

/** 이름을 비웠을 때 쓰는 이름. 물 마시기는 혼자면 "물 9잔 마시기", 짝꿍과 함께면 잔 수 없이 "물 마시기" */
export function defaultTitle(form: ChallengeForm): string {
  if (form.waterCups == null) return form.templateTitle
  return partnerIdsOf(form).length > 0 ? WATER_LABEL : `물 ${form.waterCups}잔 마시기`
}

/** 습관 목록에 보일 이름. 물은 사람마다 잔 수가 달라서 기본 이름("물 6잔 마시기") 대신 잔 수 없이 (12/24) */
export function templateLabel(template: ChallengeTemplate): string {
  return template.category === 'WATER' ? WATER_LABEL : template.title
}

/** 이름에 넣을 잔 수를 아직 모름 : 권하는 잔 수를 불러오는 중(undefined)이고, 직접 고르지도 이름을 쓰지도 않았고, 혼자일 때 */
export function isWaitingForCups(form: ChallengeForm, chosen: number | null, recommended: number | null | undefined): boolean {
  return recommended === undefined && chosen === null && partnerIdsOf(form).length === 0 && !form.title.trim()
}

/** 8-7 요청. 짝꿍 1명이면 PAIR, 2~3명이면 GROUP, 없으면 혼자(SOLO, 초대 없음) */
export function toCreateRequest(form: ChallengeForm): ChallengeCreateBody {
  const partnerIds = partnerIdsOf(form)
  const title = form.title.trim() || (form.waterCups == null ? '' : defaultTitle(form))
  return {
    challenge_template_id: form.templateId,
    ...(title ? { title } : {}),
    times_per_week: clampTimesPerWeek(form.timesPerWeek),
    starts_on: form.startsOn,
    ends_on: form.endsOn || null,
    mode: partnerIds.length === 0 ? 'SOLO' : partnerIds.length === 1 ? 'PAIR' : 'GROUP',
    invite_user_ids: partnerIds,
  }
}

/** 목록 한 줄 아래 문구 (11/19 결정 : 이번 주 N회, 누적 먼저, 연속은 뒤). 값이 없으면 그 조각만 뺌 */
export function challengeSubText(challenge: Challenge): string {
  const parts = [`주 ${challenge.this_week.target}회`]
  if (challenge.total_checked !== undefined) parts.push(`누적 ${challenge.total_checked}회`)
  if (challenge.streak_weeks) parts.push(`연속 ${challenge.streak_weeks}주`)
  return parts.join(', ')
}

/** 카드에 누구와 하는지 (12/30). 나만 하는 챌린지엔 안 적고, 짝꿍이 나가 고르는 중일 때도 안 적음 */
export function challengeWho(challenge: Challenge): string | undefined {
  if (challenge.decision_required) return undefined
  if (!challenge.partners) return challenge.mode && challenge.mode !== 'SOLO' ? '짝꿍과 함께' : undefined // 예전 서버
  const joined = challenge.partners.filter(({ status }) => status === 'JOINED')
  if (joined.length === 1) return `${joined[0].nickname}님과 둘이`
  if (joined.length > 1) return `${joined[0].nickname}님 외 ${joined.length - 1}명과 함께`
  return challenge.partners.length > 0 ? '짝꿍의 수락을 기다리고 있어요' : undefined
}

/** 실제로 끝난 날 (KST): 직접 끝냈으면 ended_at 날짜, 아니면 ends_on (8-9 PAST 정렬과 같은 기준, #354) */
export function pastEndDay(item: PastChallenge): string {
  if (!item.ended_at) return item.ends_on ?? ''
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul' }).format(new Date(item.ended_at))
}

const monthDay = (day: string) => `${Number(day.slice(5, 7))}/${Number(day.slice(8, 10))}`

/**
 * S-13 지난 챌린지 한 줄 : 아래 "11/17 ~ 12/7, 누적 9회", 오른쪽 "4주 중 3주 달성" (다 채우면 "4주 모두 달성")
 * 끝난 방식은 종료일을 정했는데 그 전에 내가 끝냈을 때만 "기간 전 마침". 기간이 다 됐거나 종료일 없이 끝낸 건 표시 안 함 (12/11 지연, #354)
 */
export function pastChallengeText(item: PastChallenge): { sub: string; meta: string } {
  const start = item.my_started_on ?? item.starts_on // 늦게 참여했으면 내 참여 시작일부터 (달성 주와 같은 기준, 지희 #362)
  const end = pastEndDay(item)
  if (end < start) return { sub: '시작하기 전에 끝낸 챌린지예요.', meta: '' } // 기간을 거꾸로 쓰지 않음 (현지 #362, #354)
  const sub = `${monthDay(start)} ~ ${monthDay(end)}, 누적 ${item.total_checked}회`
  const beforeEnd = item.end_type === 'EARLY' && item.ends_on !== null
  const allMet = item.total_weeks > 0 && item.achieved_weeks === item.total_weeks
  return {
    // 줄이 넘치면 "기간 전 마침"이 단어 중간에서 끊기지 않고 통째로 내려가게 붙는 공백(\u00a0)
    sub: beforeEnd ? `${sub}, 기간\u00a0전\u00a0마침` : sub,
    meta: allMet ? `${item.total_weeks}주 모두 달성` : `${item.total_weeks}주 중 ${item.achieved_weeks}주 달성`,
  }
}

/** 끝난 챌린지 "다시 도전하기" : 같은 습관, 같은 주 목표로 만들기(S-14) ②를 엶. 직접 만든 거면 습관 고르기 ①부터 (#354) */
export function retryChallengePath(templateId: number | null, timesPerWeek: number): string {
  if (templateId === null) return '/challenges/new'
  return `/challenges/new?template=${templateId}&times=${clampTimesPerWeek(timesPerWeek)}`
}

/** S-13 "해 볼 수 있는 챌린지": 이미 진행 중인 기본 습관은 뺌 (12/4). 직접 만든 챌린지(id 없음)는 영향 없음 */
export function availableTemplates(templates: ChallengeTemplate[], challenges: Challenge[]): ChallengeTemplate[] {
  const inUse = new Set(challenges.map((challenge) => challenge.challenge_template_id).filter((id) => id != null))
  return templates.filter((template) => !inUse.has(template.id))
}

/** 체크, 취소가 저장된 줄만 바로 바꿈 (오늘 체크 여부, 이번 주 횟수). 목록을 다시 받기 전에 화면을 맞추는 용도 (#397) */
export function applyTodayCheck(items: Challenge[], id: number, checked: boolean): Challenge[] {
  return items.map((item) =>
    item.id !== id || item.checked_today === checked
      ? item
      : {
          ...item,
          checked_today: checked,
          this_week: { ...item.this_week, checked: Math.max(0, item.this_week.checked + (checked ? 1 : -1)) },
        },
  )
}

/**
 * 시작 버튼 위 한 줄 요약 (화면 개선안 M06, 12/15) : 무엇을, 언제부터 언제까지, 주 몇 회 + 누구와
 * 날짜가 비었으면(아직 안 고름) 기간은 빼고, 종료일이 없으면 "끝나는 날 없음"
 */
export function formSummary(form: ChallengeForm, partnerNames: string[]): { what: string; who: string } {
  const name = form.title.trim() || defaultTitle(form)
  const period = form.startsOn ? `${monthDay(form.startsOn)} ~ ${form.endsOn ? monthDay(form.endsOn) : '끝나는 날 없음'}` : null
  return {
    what: [name, period, `주 ${form.timesPerWeek}회`].filter(Boolean).join(', '),
    who: partnerNames.length > 0 ? `짝꿍 ${partnerNames.map((name) => `${name}님`).join(', ')}과 함께해요` : '혼자 시작해요',
  }
}
