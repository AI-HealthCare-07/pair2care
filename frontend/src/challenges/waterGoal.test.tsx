// 물 마시기 챌린지 : 몸무게에 맞는 잔 수, 짝꿍에게는 잔 수가 안 가는지
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import WaterCupsField from '../components/challenge/WaterCupsField'
import { WaterGoalNoteView } from '../components/challenge/WaterGoalNote'
import { defaultTitle, formSummary, isWaitingForCups, templateLabel, toCreateRequest, type ChallengeForm } from './challengeForm'
import { clampCups, recommendedCups } from './waterGoal'

describe('몸무게에 맞는 잔 수', () => {
  it('몸무게(kg) x 30mL를 한 잔 200mL로 나눔', () => {
    expect(recommendedCups(60)).toBe(9)
    expect(recommendedCups(50)).toBe(8) // 7.5잔은 올림
  })

  it('6잔에서 10잔(2L) 사이로만 권함', () => {
    expect(recommendedCups(35)).toBe(6)
    expect(recommendedCups(120)).toBe(10)
  })

  it('몸무게가 없거나 이상하면 권하지 않음', () => {
    for (const weight of [null, undefined, 0, -5, Number.NaN, true]) expect(recommendedCups(weight)).toBeNull()
  })

  it('직접 고를 때는 6잔보다 적게도 됨 (물을 줄여야 하는 사람)', () => {
    expect(clampCups(3)).toBe(3)
    expect(clampCups(0)).toBe(1)
    expect(clampCups(11)).toBe(10)
  })
})

describe('챌린지 이름', () => {
  const water: ChallengeForm = {
    templateId: 2,
    templateTitle: '물 6잔 마시기',
    title: '',
    timesPerWeek: 5,
    startsOn: '2026-12-23',
    endsOn: '',
    waterCups: 9,
  }

  it('혼자면 고른 잔 수가 이름에 들어감', () => {
    expect(toCreateRequest(water).title).toBe('물 9잔 마시기')
    expect(formSummary(water, null).what).toContain('물 9잔 마시기')
  })

  it('9잔을 고른 뒤 짝꿍을 골라도 요청 어디에도 9잔이 없음', () => {
    const pair: ChallengeForm = { ...water, mode: 'PAIR', partnerUserId: 7 }
    const request = toCreateRequest(pair)
    expect(request.title).toBe('물 마시기')
    expect(JSON.stringify(request)).not.toMatch(/9|잔/)
    expect(formSummary(pair, '민수').what).not.toContain('잔')
  })

  it('이름을 직접 쓰면 쓴 그대로', () => {
    expect(toCreateRequest({ ...water, title: ' 아침 물 ' }).title).toBe('아침 물')
  })

  it('물이 아닌 습관은 지금처럼 title을 빼서 서버가 기본 이름을 씀', () => {
    const walk: ChallengeForm = { ...water, templateId: 1, templateTitle: '10분 걷기', waterCups: null }
    expect(defaultTitle(walk)).toBe('10분 걷기')
    expect(toCreateRequest(walk)).not.toHaveProperty('title')
  })
})

describe('몸무게를 불러오기 전 저장 막기', () => {
  const form: ChallengeForm = { templateId: 2, templateTitle: '물 6잔 마시기', title: '', timesPerWeek: 5, startsOn: '2026-12-23', endsOn: '' }

  it('불러오는 중이면 기다림, 다 불러왔거나 몸무게가 없으면 안 기다림', () => {
    expect(isWaitingForCups(form, null, undefined)).toBe(true)
    expect(isWaitingForCups(form, null, 9)).toBe(false)
    expect(isWaitingForCups(form, null, null)).toBe(false)
  })

  it('직접 골랐거나, 이름을 썼거나, 짝꿍과 함께면 안 기다림', () => {
    expect(isWaitingForCups(form, 3, undefined)).toBe(false)
    expect(isWaitingForCups({ ...form, title: '아침 물' }, null, undefined)).toBe(false)
    expect(isWaitingForCups({ ...form, mode: 'PAIR', partnerUserId: 7 }, null, undefined)).toBe(false)
  })
})

describe('만들기 화면의 잔 수 칸', () => {
  const field = (title: string, isPair = false, recommended: number | null | undefined = 9, cups = 3) =>
    renderToStaticMarkup(<WaterCupsField isPair={isPair} title={title} cups={cups} recommended={recommended} onChange={() => undefined} />)

  it('이름을 비우면 잔 수를 고를 수 있음', () => {
    expect(field('')).toContain('하루 3잔')
    expect(field('')).toContain('한 잔 늘리기')
  })

  it('이름을 직접 쓰면 저장되지 않는 잔 수 고르기를 숨기고 알려 줌', () => {
    expect(field('아침 물')).not.toContain('한 잔 늘리기')
    expect(field('아침 물')).toContain('따로 저장되지 않아요')
    for (const title of ['아침 물 3잔', '물 2L 마시기', '물 1,500ml']) expect(field(title)).toContain('이름에 쓴 양을 목표로')
  })

  it('짝꿍과 함께면 숨기고, 심장과 콩팥 안내는 늘 보임', () => {
    expect(field('', true)).not.toContain('한 잔 늘리기')
    for (const html of [field(''), field('아침 물'), field('', true)]) expect(html).toContain('심부전이나 콩팥병')
  })

  it('짝꿍과 함께여도 내 잔 수를 바로 보여 줌, 몸무게가 없으면 6잔', () => {
    expect(field('', true)).toContain('나는 하루 9잔쯤')
    expect(field('아침 물', true)).toContain('나는 하루 9잔쯤')
    expect(field('', true, null)).toContain('나는 하루 6잔부터')
  })

  it('짝꿍과 함께하며 이름에 물의 양을 쓰면 짝꿍 화면에서는 빠진다고 알려 줌', () => {
    for (const title of ['물 10잔 마시기', '물 2L 마시기', '물 2ℓ 마시기'])
      expect(field(title, true)).toContain('짝꿍 화면에는 물의 양을 뺀 이름이')
  })

  it('10잔일 때만 왜 10잔까지인지 알려 줌', () => {
    expect(field('', false, 10, 10)).toContain('10잔까지만 권해요')
    expect(field('', true, 10, 10)).toContain('10잔까지만 권해요')
    expect(field('', false, 9, 9)).not.toContain('10잔까지만')
    expect(field('', true, 9, 9)).not.toContain('10잔까지만')
  })
})

describe('습관 목록의 이름', () => {
  it('물은 잔 수 없이, 다른 습관은 그대로', () => {
    expect(templateLabel({ id: 2, title: '물 6잔 마시기', category: 'WATER', default_times_per_week: 5 })).toBe('물 마시기')
    expect(templateLabel({ id: 1, title: '10분 걷기', category: 'WALK', default_times_per_week: 3 })).toBe('10분 걷기')
  })
})

describe('상세 화면 안내', () => {
  const note = (title: string, cups: number | null | undefined) => renderToStaticMarkup(<WaterGoalNoteView title={title} cups={cups} />)

  it('이름에 잔 수가 없으면 내 잔 수를 보여 줌, 몸무게가 없으면 6잔', () => {
    expect(note('물 마시기', 9)).toContain('하루 9잔쯤')
    expect(note('물 마시기', 9)).toContain('나에게만 보여요')
    expect(note('물 마시기', null)).toContain('하루 6잔')
  })

  it('불러오는 중에는 6잔을 먼저 보여 주지 않음', () => {
    expect(note('물 마시기', undefined)).not.toContain('6잔')
  })

  it('이름에 잔 수가 있으면 다른 잔 수를 또 말하지 않음', () => {
    expect(note('물 7잔 마시기', 9)).not.toContain('9잔')
  })

  it('심장, 콩팥 안내와 출처는 늘 보임', () => {
    for (const html of [note('물 마시기', 9), note('물 7잔 마시기', null)]) {
      expect(html).toContain('심부전이나 콩팥병')
      expect(html).toContain('질병관리청')
    }
  })
})
