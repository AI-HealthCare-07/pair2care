import { beforeEach, describe, expect, it, vi } from 'vitest'
import { listChallenges, listChallengeTemplates, type Challenge } from '../api/challenges'
import type { TrendPoint } from '../api/dashboard'
import type { HealthProfile } from '../api/healthProfiles'
import { healthProfilesApi } from '../api/healthProfilesApi'
import type { RiskLevel, SimulationResult } from '../api/predictions'
import { simulateHabits } from '../api/predictions.mock'
import { predictionsApi } from '../api/predictionsApi'
import { isBarelyChanged, nextStepCandidates, pickNextStep, storyTitle, weekRecord } from './dashboardStory'
import { loadNextStep } from './loadNextStep'
import { RECORD_TYPES } from './recordTypes'

vi.mock('../api/challenges', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../api/challenges')>()),
  listChallenges: vi.fn(),
  listChallengeTemplates: vi.fn(),
}))

const point = (level: RiskLevel, score: number): TrendPoint => ({ week_start: '2026-12-21', score, level, prediction_id: 1, criteria_level: null })
const profile = (rest: Record<string, number>) => ({ height_cm: 170, weight_kg: 60, alcohol_frequency: 8, smoking_current: 8, heated_tobacco: 8, ...rest }) as unknown as HealthProfile
const result = (before: number, after: number, disease: SimulationResult['disease'] = 'HYPERTENSION'): SimulationResult => ({
  disease,
  before: { score: before, level: 'CAUTION' },
  after: { score: after, level: 'CAUTION' },
})

describe('지금 어때요 (storyTitle)', () => {
  const down = { change: 'DOWN' as const, rows: [] }
  const up = { change: 'UP' as const, rows: [] }
  it('단계가 바뀌면 단계를, 같은 단계 안이면 지난번보다만 말함', () => {
    expect(storyTitle('HYPERTENSION', [point('HIGH', 64), point('CAUTION', 47)], down)).toBe('혈압 관리 지수가 주의 단계로 내려왔어요')
    expect(storyTitle('HYPERTENSION', [point('HIGH', 71), point('HIGH', 64)], down)).toBe('지난번보다 혈압 관리 지수가 낮아졌어요')
    expect(storyTitle('DIABETES', [point('LOW', 20), point('CAUTION', 35)], up)).toBe('혈당 관리 지수가 주의 단계로 올라갔어요')
    expect(storyTitle('DIABETES', [point('CAUTION', 35), point('CAUTION', 40)], up)).toBe('지난번보다 혈당 관리 지수가 높아졌어요')
  })
  it('다시 계산한 근거(note)가 없으면 막대가 내려가도 낮아졌다고 하지 않음 (REQ-NFR-003)', () => {
    expect(storyTitle('HYPERTENSION', [point('HIGH', 64), point('CAUTION', 47)], null)).toBe('혈압 관리 지수는 지금 주의 단계예요')
  })
})

describe('이번 주 기록 (weekRecord)', () => {
  const type = (disease: string) => RECORD_TYPES.find((t) => t.trendDisease === disease)!
  const TUESDAY = '2026-12-22'
  it('혈압은 수축기로, 혈당은 평균으로 지난주 같은 요일까지와 비교', () => {
    const bp = { avg_value: 131.2, avg_value2: 83.5, vs_last_week: { systolic: { direction: 'DOWN' as const, difference: 3.5 } } }
    expect(weekRecord(type('HYPERTENSION'), bp, TUESDAY)).toEqual({ value: '131/84 mmHg', versus: '수축기가 지난주 월~화보다 4 낮아요' })
    const sugar = { avg_value: 110, vs_last_week: { average: { direction: 'UP' as const, difference: 6 } } }
    expect(weekRecord(type('DIABETES'), sugar, TUESDAY)?.versus).toBe('지난주 월~화보다 6 높아요')
  })
  it('차이가 반올림해 0이면 비슷해요, 지난주 기록이 없으면 비교 없음, 이번 주 기록이 없으면 null', () => {
    const bp = { avg_value: 130, avg_value2: 80, vs_last_week: { systolic: { direction: 'UP' as const, difference: 0.3 } } }
    expect(weekRecord(type('HYPERTENSION'), bp, TUESDAY)?.versus).toBe('지난주와 비슷해요')
    expect(weekRecord(type('HYPERTENSION'), { ...bp, vs_last_week: null }, TUESDAY)?.versus).toBeNull()
    expect(weekRecord(type('HYPERTENSION'), undefined, TUESDAY)).toBeNull()
  })
})

describe('이것 하나 후보 (nextStepCandidates)', () => {
  const categories = (rest: Record<string, number>) => nextStepCandidates(profile(rest)).map((step) => step.category)
  it('나에게 해당하는 습관만', () => {
    expect(categories({})).toEqual([]) // 술, 담배 안 하고 체중도 낮음
    expect(categories({ alcohol_frequency: 3 })).toEqual([]) // 월 1회 정도는 권하지 않음
    expect(categories({ smoking_current: 1, alcohol_frequency: 6, weight_kg: 80 })).toEqual(['NO_SMOKING', 'LESS_ALCOHOL', 'WEIGHT'])
    expect(categories({ smoking_current: 3, heated_tobacco: 3 })).toEqual([]) // 이미 끊음
  })
  it('담배는 피우는 것을 모두, 술은 한 단계만 줄임', () => {
    expect(nextStepCandidates(profile({ smoking_current: 1, heated_tobacco: 2 }))[0].changes).toEqual({ smoking_current: 3, heated_tobacco: 3 })
    const [drink] = nextStepCandidates(profile({ alcohol_frequency: 5 }))
    expect([drink.changes, drink.detail]).toEqual([{ alcohol_frequency: 4 }, '주 2~3회 → 월 2~4회'])
  })
  it('체중은 2kg 줄인 뒤에도 BMI 23 이상일 때만', () => {
    expect(categories({ weight_kg: 68.5 })).toEqual(['WEIGHT']) // 66.5kg = 23.01
    expect(categories({ weight_kg: 68.4 })).toEqual([]) // 66.4kg = 22.98
    const [weight] = nextStepCandidates(profile({ weight_kg: 80 }))
    expect([weight.title, weight.detail]).toEqual(['체중 2kg 줄이기를 시작해 볼까요?', '80 → 78kg, 천천히 줄여도 괜찮아요']) // 일주일 목표로 읽히지 않게 (#668 성은 리뷰)
  })
  it('줄인 체중이 5-4 최솟값 25kg보다 낮으면 체중만 빼고 다른 후보는 남김', () => {
    expect(categories({ height_cm: 100, weight_kg: 26, alcohol_frequency: 5 })).toEqual(['LESS_ALCOHOL'])
    expect(categories({ height_cm: 100, weight_kg: 27 })).toEqual(['WEIGHT'])
  })
})

describe('이것 하나 고르기 (pickNextStep, loadNextStep)', () => {
  const [smoke, drink] = nextStepCandidates(profile({ smoking_current: 1, alcohol_frequency: 5 }))
  it('그 질환 예상이 가장 많이 낮아지는 것. 안 낮아지면 null', () => {
    expect(pickNextStep('HYPERTENSION', [{ step: smoke, results: [result(47, 46)] }, { step: drink, results: [result(47, 38)] }])?.category).toBe('LESS_ALCOHOL')
    expect(pickNextStep('HYPERTENSION', [{ step: smoke, results: [result(47, 47)] }])).toBeNull()
    expect(pickNextStep('HYPERTENSION', [{ step: smoke, results: [result(47, 30, 'DIABETES')] }])).toBeNull() // 다른 질환 결과는 안 봄
    expect(pickNextStep('HYPERTENSION', [])).toBeNull()
  })
  it('변화가 거의 없다는 안내는 혈압의 금연만', () => {
    expect(isBarelyChanged('HYPERTENSION', 'NO_SMOKING')).toBe(true)
    expect(isBarelyChanged('DIABETES', 'NO_SMOKING')).toBe(false)
    expect(isBarelyChanged('HYPERTENSION', 'LESS_ALCOHOL')).toBe(false)
  })
  it('가짜 모드도 혈당과 혈압 둘 다 하나를 고를 수 있음', async () => {
    const tried = [{ step: drink, results: await simulateHabits(drink.changes) }]
    expect(pickNextStep('DIABETES', tried)?.category).toBe('LESS_ALCOHOL')
    expect(pickNextStep('HYPERTENSION', tried)?.category).toBe('LESS_ALCOHOL')
  })

  beforeEach(() => {
    vi.spyOn(healthProfilesApi, 'getLatestHealthProfile').mockResolvedValue(profile({ alcohol_frequency: 5 }))
    vi.spyOn(predictionsApi, 'simulateHabits').mockResolvedValue([result(47, 38)])
    vi.mocked(listChallengeTemplates).mockResolvedValue([{ id: 5, title: '술 없는 날', category: 'LESS_ALCOHOL', default_times_per_week: 4 }])
    vi.mocked(listChallenges).mockResolvedValue([])
  })
  const load = () => loadNextStep('HYPERTENSION', new AbortController().signal)
  const mine = (status: Challenge['status'], my_status: Challenge['my_status']) => [{ id: 9, challenge_template_id: 5, status, my_status } as Challenge]

  it('그 습관이 골라진 만들기 화면으로 보냄', async () => {
    expect(await load()).toMatchObject({ to: '/challenges/new?template=5', isDoing: false })
  })
  it('이미 하는 중이면 그 챌린지로, 끝났거나 초대만 받았으면 만들기로', async () => {
    vi.mocked(listChallenges).mockResolvedValueOnce(mine('ACTIVE', 'JOINED'))
    expect(await load()).toMatchObject({ to: '/challenges/9', isDoing: true })
    vi.mocked(listChallenges).mockResolvedValueOnce(mine('ENDED', 'JOINED'))
    expect((await load())?.isDoing).toBe(false)
    vi.mocked(listChallenges).mockResolvedValueOnce(mine('ACTIVE', 'INVITED'))
    expect((await load())?.isDoing).toBe(false)
  })
  it('설문을 기다리는 사이 화면을 떠나면 미리 계산을 부르지 않음', async () => {
    const simulate = vi.spyOn(predictionsApi, 'simulateHabits').mockClear()
    const controller = new AbortController()
    const loading = loadNextStep('HYPERTENSION', controller.signal)
    controller.abort()
    await expect(loading).rejects.toThrow()
    expect(simulate).not.toHaveBeenCalled()
  })
  it('미리 계산이 하나라도 실패하면 나머지로 고르지 않음', async () => {
    vi.spyOn(healthProfilesApi, 'getLatestHealthProfile').mockResolvedValue(profile({ smoking_current: 1, alcohol_frequency: 5 }))
    vi.spyOn(predictionsApi, 'simulateHabits').mockResolvedValueOnce([result(47, 46)]).mockRejectedValueOnce(new Error('503'))
    await expect(load()).rejects.toThrow('503')
  })
  it('권할 것이 없으면 챌린지를 부르지 않고 null', async () => {
    vi.mocked(listChallenges).mockClear()
    vi.spyOn(predictionsApi, 'simulateHabits').mockResolvedValue([])
    expect(await load()).toBeNull()
    expect(listChallenges).not.toHaveBeenCalled()
  })
})
