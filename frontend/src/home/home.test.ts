// frontend/src/home/home.test.ts
// 홈(S-12) 화면 규칙: 건강 나이 높은 쪽 하나 고르기, 날짜 문구, 출처 번호

import { describe, expect, it } from 'vitest'
import type { LatestPrediction, LatestPredictionsResponse } from '../api/predictions'
import {
  applyCheck,
  EMPTY_CHALLENGE_ACTION,
  homeDateLabel,
  homeHeadline,
  homeSevereBloodPressure,
  pickHomeHealthAge,
  showsChallengeSkeleton,
  usedSources,
  withoutCitations,
} from './homeView'

function row(overrides: Partial<LatestPrediction>): LatestPrediction {
  return {
    id: 1,
    disease: 'DIABETES',
    method: 'MODEL',
    score: 30,
    level: 'CAUTION',
    health_age: { decade: 40, actual_age: 45, out_of_range: null },
    created_at: '2026-11-25T10:00:00+09:00',
    ...overrides,
  }
}

function latest(predictions: LatestPrediction[]): LatestPredictionsResponse {
  return { health_profile_id: 1, predictions, managed_diseases: [], skipped_reason: null, metabolic_syndrome: null }
}

describe('pickHomeHealthAge (높은 쪽 하나)', () => {
  it('단계가 높은 질환이 먼저 (점수가 낮아도)', () => {
    const picked = pickHomeHealthAge(
      latest([
        row({ disease: 'DIABETES', level: 'CAUTION', score: 59 }),
        row({ id: 2, disease: 'HYPERTENSION', level: 'HIGH', score: 60, health_age: { decade: 50, actual_age: 45, out_of_range: null } }),
      ]),
    )
    expect(picked?.disease).toBe('HYPERTENSION')
    expect(picked?.line.level).toBe('50대 수준')
  })

  it('단계가 같으면 점수보다 건강 나이 높은 쪽 (12/4, 둘 다 낮음인데 30대 쪽이 보이던 문제)', () => {
    const picked = pickHomeHealthAge(
      latest([
        row({ level: 'LOW', score: 15, health_age: { decade: 30, actual_age: 45, out_of_range: null } }),
        row({ id: 2, disease: 'HYPERTENSION', level: 'LOW', score: 12, health_age: { decade: 40, actual_age: 45, out_of_range: null } }),
      ]),
    )
    expect(picked?.disease).toBe('HYPERTENSION')
    expect(picked?.line.level).toBe('40대 수준')
  })

  it('69세 초과가 가장 높고 30세 미만이 가장 낮음', () => {
    const above = { decade: null, actual_age: 65, out_of_range: 'ABOVE' as const }
    const below = { decade: null, actual_age: 35, out_of_range: 'BELOW' as const }
    expect(
      pickHomeHealthAge(latest([row({ score: 90, health_age: { decade: 60, actual_age: 65, out_of_range: null } }), row({ id: 2, disease: 'HYPERTENSION', score: 10, health_age: above })]))?.disease,
    ).toBe('HYPERTENSION')
    expect(
      pickHomeHealthAge(latest([row({ score: 10 }), row({ id: 2, disease: 'HYPERTENSION', score: 90, health_age: below })]))?.disease,
    ).toBe('DIABETES')
  })

  it('단계와 건강 나이가 같으면 점수 높은 쪽, 그것도 같으면 당뇨', () => {
    expect(pickHomeHealthAge(latest([row({ score: 31 }), row({ id: 2, disease: 'HYPERTENSION', score: 40 })]))?.disease).toBe(
      'HYPERTENSION',
    )
    expect(pickHomeHealthAge(latest([row({ id: 2, disease: 'HYPERTENSION' }), row({})]))?.disease).toBe('DIABETES')
  })

  it('기준표 행·건강 나이 null은 후보가 아님', () => {
    const picked = pickHomeHealthAge(
      latest([
        row({ disease: 'HYPERTENSION', level: 'HIGH', score: 70, health_age: null }),
        row({ id: 2, method: 'CHECKUP_CRITERIA', score: null, level: 'HIGH', health_age: null }),
        row({ id: 3, level: 'LOW', score: 10 }),
      ]),
    )
    expect(picked?.disease).toBe('DIABETES')
  })

  it('진단받은 질환은 행이 없어서 빠지고, 후보가 없으면 null', () => {
    expect(pickHomeHealthAge({ ...latest([]), managed_diseases: ['DIABETES', 'HYPERTENSION'] })).toBeNull()
  })
})

describe('homeDateLabel', () => {
  it('서울 기준 "11월 25일 수요일"', () => {
    expect(homeDateLabel(new Date('2026-11-25T01:00:00Z'))).toBe('11월 25일 수요일')
  })

  it('UTC 전날 밤이어도 서울 날짜로', () => {
    expect(homeDateLabel(new Date('2026-11-24T16:30:00Z'))).toBe(homeDateLabel(new Date('2026-11-25T03:00:00Z')))
  })
})

describe('usedSources', () => {
  it('본문에 나온 번호의 출처만', () => {
    const sources = [
      { number: 1, title: 'A' },
      { number: 2, title: 'B' },
    ]
    expect(usedSources('계단으로 올라가 볼까요? [2]', sources)).toEqual([{ number: 2, title: 'B' }])
    expect(usedSources('근거가 충분하지 않아요.', sources)).toEqual([])
  })

  it('화면 문장에서는 출처 번호를 뺌', () => {
    expect(withoutCitations('금연 상담 방법을 찾아보는 건 어때요? [1]')).toBe('금연 상담 방법을 찾아보는 건 어때요?')
    expect(withoutCitations('근거가 충분하지 않아요.')).toBe('근거가 충분하지 않아요.')
  })
})

describe('homeSevereBloodPressure (홈 혈압 매우 높음 한 줄)', () => {
  const bp = (band: 'HIGH' | 'SEVERE', diastolic: 'HIGH' | null = 'HIGH') => ({
    checked_on: '2026-12-01',
    bands_version: '2026-12-01',
    blood_pressure: { band, systolic_bp: band, diastolic_bp: diastolic },
    fasting_glucose: 'NORMAL' as const,
    hba1c: null,
  })

  it('두 질환 다 관리 중(건강 나이 없음)이어도 SEVERE면 날짜 제목과 S-09 문장', () => {
    const managed: LatestPredictionsResponse = { ...latest([]), managed_diseases: ['HYPERTENSION', 'DIABETES'], checkup_bands: bp('SEVERE') }
    expect(pickHomeHealthAge(managed)).toBeNull()
    expect(homeSevereBloodPressure(managed)).toEqual({
      heading: '검진 수치(2026.12.01) 기준',
      text: '혈압이 매우 높아요. 가능한 빨리 진료를 받아 보세요',
    })
  })

  it('수축기만 넣었으면 S-09처럼 "수축기 혈압이"', () => {
    expect(homeSevereBloodPressure({ ...latest([]), checkup_bands: bp('SEVERE', null) })?.text).toMatch(/^수축기 혈압이 매우 높아요/)
  })

  it('HIGH, 혈압 없음, checkup_bands 없음(옛 서버), 임신 중은 null', () => {
    expect(homeSevereBloodPressure({ ...latest([]), checkup_bands: bp('HIGH') })).toBeNull()
    expect(homeSevereBloodPressure({ ...latest([]), checkup_bands: { ...bp('HIGH'), blood_pressure: null } })).toBeNull()
    expect(homeSevereBloodPressure(latest([]))).toBeNull()
    expect(homeSevereBloodPressure({ ...latest([]), skipped_reason: 'PREGNANT', checkup_bands: bp('SEVERE') })).toBeNull()
  })
})

describe('EMPTY_CHALLENGE_ACTION (화면 개선안 M05)', () => {
  it('챌린지가 없으면 목록이 아니라 만들기 화면으로', () => {
    expect(EMPTY_CHALLENGE_ACTION).toEqual({ label: '챌린지 만들기', to: '/challenges/new' })
  })
})

describe('homeHeadline (홈 맨 위 한 줄, 12/23)', () => {
  it('몇 개 중 몇 개인지 챌린지라고 밝혀서 보여 줌', () => {
    expect(homeHeadline({ done: 0, total: 3 })).toBe('오늘 챌린지, 하나부터 해 볼까요?')
    expect(homeHeadline({ done: 1, total: 3 })).toBe('오늘 챌린지 3개 중 1개 했어요')
    expect(homeHeadline({ done: 3, total: 3 })).toBe('오늘 챌린지를 모두 했어요')
  })

  it('챌린지가 없으면 시작하자고, 아직 모르면 인사만', () => {
    expect(homeHeadline({ done: 0, total: 0 })).toBe('새 챌린지를 시작해 볼까요?')
    expect(homeHeadline(null)).toBe('오늘도 반가워요')
  })
})

describe('showsChallengeSkeleton (체크 뒤 화면 밀림, 12/18)', () => {
  it('처음 불러올 때(보이는 목록 없음)만 로딩 칸', () => {
    expect(showsChallengeSkeleton(true, 0)).toBe(true)
  })

  it('체크 뒤 다시 불러올 땐 보이던 목록을 두고 로딩 칸을 안 끼움', () => {
    expect(showsChallengeSkeleton(true, 1)).toBe(false)
  })

  it('다 불러오면 없음', () => {
    expect(showsChallengeSkeleton(false, 0)).toBe(false)
  })
})

describe('applyCheck (#533 현지 리뷰 : 저장 뒤 다시 불러오는 사이 체크 전 상태가 보이지 않게)', () => {
  const row = (id: number, checked_today: boolean, checked: number) => ({ id, checked_today, this_week: { checked, target: 3 } })

  it('체크하면 그 줄만 체크 상태와 횟수가 오름', () => {
    expect(applyCheck([row(1, false, 1), row(2, false, 0)], 1)).toEqual([row(1, true, 2), row(2, false, 0)])
  })

  it('취소하면 횟수가 내려감', () => {
    expect(applyCheck([row(1, true, 2)], 1)).toEqual([row(1, false, 1)])
  })
})
