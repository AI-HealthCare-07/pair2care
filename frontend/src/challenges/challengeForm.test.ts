import { describe, expect, it } from 'vitest'
import type { Challenge, ChallengeTemplate } from '../api/challenges'
import { applyTodayCheck, availableTemplates, challengeSubText, challengeWho, clampTimesPerWeek, pastChallengeText,
  retryChallengePath, formErrors, toCreateRequest, togglePartner, type ChallengeForm, formSummary } from './challengeForm'

const TODAY = '2026-12-03'
const form = (overrides: Partial<ChallengeForm> = {}): ChallengeForm => ({
  templateId: 1,
  templateTitle: '10분 걷기',
  title: '',
  timesPerWeek: 3,
  startsOn: TODAY,
  endsOn: '',
  ...overrides,
})

describe('챌린지 만들기 요청 (api.md 8-7)', () => {
  it('직접 만들기 : 습관 id 없이 이름을 써서 보냄, 이름이 비면 보내기 전에 막음 (12/16)', () => {
    const custom = form({ templateId: null, templateTitle: '', isCustom: true, title: ' 단 음료 대신 보리차 ' })
    expect(formErrors(custom, TODAY)).toEqual({})
    expect(toCreateRequest(custom)).toMatchObject({ challenge_template_id: null, title: '단 음료 대신 보리차' })
    expect(formErrors({ ...custom, title: '  ' }, TODAY)).toEqual({ title: '챌린지 이름을 써 주세요.' })
    expect(formErrors(form({ templateId: null }), TODAY).template).toBe('어떤 습관으로 할지 골라 주세요.')
  })

  it('기본은 혼자 하기', () => {
    expect(toCreateRequest(form())).toEqual({
      challenge_template_id: 1,
      times_per_week: 3,
      starts_on: TODAY,
      ends_on: null,
      mode: 'SOLO',
      invite_user_ids: [],
    })
  })

  it('제목을 비우면 title을 빼서 서버가 템플릿 제목을 씀, 쓰면 앞뒤 공백을 지움', () => {
    expect(toCreateRequest(form())).not.toHaveProperty('title')
    expect(toCreateRequest(form({ title: '  점심 먹고 걷기 ' })).title).toBe('점심 먹고 걷기')
  })

  it('짝꿍 1명이면 PAIR, 2~3명이면 GROUP, 고른 사람을 모두 초대 (12/24 지희 QA)', () => {
    for (const [ids, mode] of [[[7], 'PAIR'], [[7, 8], 'GROUP'], [[7, 8, 9], 'GROUP']] as const)
      expect(toCreateRequest(form({ partnerUserIds: [...ids] }))).toMatchObject({ mode, invite_user_ids: ids })
  })

  it('짝꿍은 누르면 더하고 다시 누르면 빠짐, 네 번째는 더하지 않음', () => {
    expect(togglePartner([7], 8)).toEqual([7, 8])
    expect(togglePartner([7, 8], 7)).toEqual([8])
    const full = [7, 8, 9]
    expect(togglePartner(full, 10)).toBe(full)
    expect(togglePartner(full, 9)).toEqual([7, 8])
  })

  it('종료일이 있으면 그대로, 주 횟수는 1~7로 맞춤', () => {
    const request = toCreateRequest(form({ endsOn: '2026-12-31', timesPerWeek: 9 }))
    expect(request.ends_on).toBe('2026-12-31')
    expect(request.times_per_week).toBe(7)
    expect(clampTimesPerWeek(0)).toBe(1)
  })
})

describe('보내기 전 검사', () => {
  it('정상이면 오류 없음', () => {
    expect(formErrors(form(), TODAY)).toEqual({})
  })

  it('습관을 안 골랐거나 날짜가 어긋나면 막음', () => {
    const errors = formErrors(form({ templateId: null, startsOn: '2026-12-02', endsOn: '2026-12-01' }), TODAY)
    expect(Object.keys(errors).sort()).toEqual(['endsOn', 'startsOn', 'template'])
  })

  it('제목은 100자까지', () => {
    expect(formErrors(form({ title: '가'.repeat(101) }), TODAY).title).toBeDefined()
    expect(formErrors(form({ title: '가'.repeat(100) }), TODAY).title).toBeUndefined()
  })
})

describe('목록 한 줄 문구 (8-9)', () => {
  const challenge: Challenge = {
    id: 1,
    title: '점심 후 10분 걷기',
    status: 'ACTIVE',
    my_status: 'JOINED',
    this_week: { checked: 2, target: 3 },
    checked_today: false,
    decision_required: false,
  }

  it('주 N회, 누적, 연속 순서 (연속 0주는 뺌)', () => {
    expect(challengeSubText({ ...challenge, total_checked: 9, streak_weeks: 2 })).toBe('주 3회, 누적 9회, 연속 2주')
    expect(challengeSubText({ ...challenge, total_checked: 9, streak_weeks: 0 })).toBe('주 3회, 누적 9회')
  })

  it('값이 없는 예전 응답이면 주 횟수만', () => {
    expect(challengeSubText(challenge)).toBe('주 3회')
  })
})

describe('누구와 하는지 (12/30)', () => {
  const base: Challenge = { id: 1, title: '10분 걷기', status: 'ACTIVE', my_status: 'JOINED', this_week: { checked: 1, target: 3 }, checked_today: false, decision_required: false }
  const joined = (nickname: string) => ({ nickname, status: 'JOINED' as const })
  const invited = (nickname: string) => ({ nickname, status: 'INVITED' as const })

  it.each([
    ['아무도 없음', { partners: [] }, undefined],
    ['한 명', { partners: [joined('민수')] }, '민수님과 둘이'],
    ['세 명', { partners: [joined('민수'), joined('영희'), joined('철수')] }, '민수님 외 2명과 함께'],
    ['수락한 사람만 셈', { partners: [invited('영희'), joined('민수')] }, '민수님과 둘이'],
    ['아직 수락 전', { partners: [invited('민수')] }, '짝꿍의 수락을 기다리고 있어요'],
    ['예전 서버, 짝꿍', { mode: 'PAIR' as const }, '짝꿍과 함께'],
    ['예전 서버, 나만', { mode: 'SOLO' as const }, undefined],
    ['짝꿍이 나가 고르는 중', { mode: 'PAIR' as const, partners: [], decision_required: true }, undefined],
  ])('%s', (_name, extra, text) => {
    expect(challengeWho({ ...base, ...extra })).toBe(text)
  })
})

describe('해 볼 수 있는 챌린지 (S-13)', () => {
  const templates: ChallengeTemplate[] = [
    { id: 1, title: '10분 걷기', category: 'WALK', default_times_per_week: 3 },
    { id: 2, title: '물 6잔 마시기', category: 'WATER', default_times_per_week: 5 },
    { id: 7, title: '금연', category: 'NO_SMOKING', default_times_per_week: 7 },
  ]
  const base: Challenge = {
    id: 10,
    title: '점심 먹고 걷기',
    status: 'ACTIVE',
    my_status: 'JOINED',
    this_week: { checked: 0, target: 3 },
    checked_today: false,
    decision_required: false,
  }

  it('진행 중인 기본 습관은 빼고, 이름을 바꿔 만들어도 id로 뺌', () => {
    const result = availableTemplates(templates, [{ ...base, challenge_template_id: 1 }])
    expect(result.map((template) => template.id)).toEqual([2, 7])
  })

  it('직접 만든 챌린지(null)나 id가 없는 예전 응답은 아무것도 안 뺌', () => {
    const result = availableTemplates(templates, [{ ...base, challenge_template_id: null }, { ...base, id: 11 }])
    expect(result).toHaveLength(3)
  })
})

describe('pastChallengeText (S-13 지난 챌린지, 12/11 확정, #354)', () => {
  const base = { id: 9, title: '10분 걷기', starts_on: '2026-11-17', ends_on: '2026-12-07', ended_at: null, end_type: 'PERIOD_OVER' as const, total_checked: 9, streak_weeks: 2, total_weeks: 4, achieved_weeks: 3 }
  it('기간이 다 되면 끝난 방식은 표시 안 하고 달성 주만', () => {
    expect(pastChallengeText(base)).toEqual({ sub: '11/17 ~ 12/7, 누적 9회', meta: '4주 중 3주 달성' })
  })
  it('다 채우면 모두 달성', () => {
    expect(pastChallengeText({ ...base, achieved_weeks: 4 }).meta).toBe('4주 모두 달성')
  })
  it('종료일 전에 끝내면 끝낸 한국 날짜까지 (UTC로는 전날이어도), 기간 전 마침', () => {
    const early = { ...base, ends_on: '2026-12-31', ended_at: '2026-12-10T16:30:00Z', end_type: 'EARLY' as const }
    expect(pastChallengeText(early).sub).toBe('11/17 ~ 12/11, 누적 9회, 기간\u00a0전\u00a0마침')
  })
  it('시작하기 전에 끝냈으면 기간 대신 한 줄, 칸 없음 (현지 #362)', () => {
    const before = { ...base, starts_on: '2026-12-20', ends_on: '2026-12-31', ended_at: '2026-12-11T10:00:00+09:00', end_type: 'EARLY' as const }
    expect(pastChallengeText(before)).toEqual({ sub: '시작하기 전에 끝낸 챌린지예요.', meta: '' })
  })
  it('늦게 참여했으면 내 참여 시작일부터 (지희 #362)', () => {
    expect(pastChallengeText({ ...base, my_started_on: '2026-11-24' }).sub).toBe('11/24 ~ 12/7, 누적 9회')
  })
  it('종료일 없이 끝내면 표시 안 함', () => {
    const open = { ...base, ends_on: null, ended_at: '2026-12-10T12:00:00+09:00', end_type: 'EARLY' as const }
    expect(pastChallengeText(open).sub).toBe('11/17 ~ 12/10, 누적 9회')
  })
})

describe('retryChallengePath (끝난 챌린지 다시 도전하기, #354)', () => {
  it('기본 습관이면 그 습관과 주 목표로 만들기 ②', () => {
    expect(retryChallengePath(4, 5)).toBe('/challenges/new?template=4&times=5')
  })
  it('주 목표는 1~7로 맞춤, 직접 만든 거면 습관 고르기부터', () => {
    expect(retryChallengePath(1, 9)).toBe('/challenges/new?template=1&times=7')
    expect(retryChallengePath(null, 3)).toBe('/challenges/new')
  })
})

describe('applyTodayCheck (#397, 저장되면 그 줄만 바로 바꿈)', () => {
  const row = (id: number, checked: number, today: boolean): Challenge => ({
    id, title: '걷기', status: 'ACTIVE', my_status: 'JOINED', this_week: { checked, target: 3 }, checked_today: today, decision_required: false,
  })

  it('체크하면 오늘 체크와 이번 주 횟수가 하나 늘고, 다른 줄은 그대로', () => {
    const [a, b] = applyTodayCheck([row(1, 1, false), row(2, 2, false)], 1, true)
    expect([a.checked_today, a.this_week.checked]).toEqual([true, 2])
    expect(b).toEqual(row(2, 2, false))
  })

  it('취소하면 하나 줄고 0 밑으로는 안 내려감, 이미 같은 상태면 안 바꿈', () => {
    expect(applyTodayCheck([row(1, 0, true)], 1, false)[0].this_week.checked).toBe(0)
    const same = row(1, 2, true)
    expect(applyTodayCheck([same], 1, true)[0]).toBe(same)
  })
})

describe('formSummary (화면 개선안 M06 한 줄 요약)', () => {
  const form = { templateId: 1, templateTitle: '걷기', title: '', timesPerWeek: 3, startsOn: '2026-12-15', endsOn: '2027-01-04' }

  it('이름이 비면 습관 이름, 기간과 횟수, 짝꿍과 함께', () => {
    expect(formSummary(form, ['민수'])).toEqual({ what: '걷기, 12/15 ~ 1/4, 주 3회', who: '짝꿍 민수님과 함께해요' })
    expect(formSummary(form, ['민수', '영희']).who).toBe('짝꿍 민수님, 영희님과 함께해요')
  })

  it('종료일이 없으면 끝나는 날 없음, 짝꿍이 없으면 혼자', () => {
    expect(formSummary({ ...form, title: '점심 걷기', endsOn: '' }, [])).toEqual({ what: '점심 걷기, 12/15 ~ 끝나는 날 없음, 주 3회', who: '혼자 시작해요' })
  })
})
