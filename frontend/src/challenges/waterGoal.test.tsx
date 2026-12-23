// 물 마시기 챌린지 : 몸무게에 맞는 잔 수, 짝꿍에게는 잔 수가 안 가는지
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { WaterGoalNoteView } from '../components/challenge/WaterGoalNote'
import { defaultTitle, formSummary, toCreateRequest, type ChallengeForm } from './challengeForm'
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

describe('상세 화면 안내', () => {
  const note = (title: string, cups: number | null) => renderToStaticMarkup(<WaterGoalNoteView title={title} cups={cups} />)

  it('이름에 잔 수가 없으면 내 잔 수를 보여 줌, 몸무게가 없으면 6잔', () => {
    expect(note('물 마시기', 9)).toContain('하루 9잔쯤')
    expect(note('물 마시기', 9)).toContain('나에게만 보여요')
    expect(note('물 마시기', null)).toContain('하루 6잔')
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
