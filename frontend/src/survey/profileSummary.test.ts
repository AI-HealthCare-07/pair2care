import { describe, expect, it } from 'vitest'
import type { HealthProfile } from '../api/healthProfiles'
import { profileAnswers, profileSummary } from './profileSummary'

const base: HealthProfile = {
  id: 1,
  kind: 'ONBOARDING',
  survey_version: 'v1.2',
  created_at: '2026-12-10T09:00:00+09:00',
  height_cm: 200,
  weight_kg: 300,
  father_diabetes_history: 1,
  mother_diabetes_history: 0,
  sibling_diabetes_history: 8,
  father_hypertension_history: 9,
  mother_hypertension_history: 0,
  sibling_hypertension_history: 8,
  alcohol_frequency: 8,
  smoking_current: 1,
  cigarettes_per_day: 888,
  is_hypertension_diagnosed: false,
  is_diabetes_diagnosed: true,
  is_pregnant: null,
}

describe('profileSummary (마이 내 건강 정보)', () => {
  it('키, 몸무게에 BMI, 진단받은 병, 가족력은 "예"만, 건너뛴 8은 글로', () => {
    expect(profileSummary(base)).toEqual([
      { name: '키, 몸무게', value: '200cm, 300kg (BMI 75.0)' },
      { name: '진단받은 병', value: '당뇨' },
      { name: '가족력', value: '당뇨' },
      { name: '흡연', value: '매일' },
      { name: '음주', value: '마셔 본 적 없음' },
    ])
  })

  it('진단, 가족력이 없으면 "없음"', () => {
    const rows = profileSummary({ ...base, is_diabetes_diagnosed: false, father_diabetes_history: 0 })
    expect(rows.find((r) => r.name === '진단받은 병')?.value).toBe('없음')
    expect(rows.find((r) => r.name === '가족력')?.value).toBe('없음')
  })
})

describe('profileAnswers (전체 답)', () => {
  it('남성은 임신 문항을 빼고, 888은 "해당 없음", 없는 값은 "응답 없음"', () => {
    const rows = profileAnswers(base, 'MALE')
    expect(rows.some((r) => r.name.includes('임신'))).toBe(false)
    expect(rows.find((r) => r.name.includes('몇 개비'))?.value).toBe('해당 없음')
    expect(rows.find((r) => r.name.includes('허리둘레'))?.value).toBe('응답 없음')
    expect(rows).toHaveLength(20)
  })

  it('여성은 임신 문항까지 21개', () => {
    expect(profileAnswers(base, 'FEMALE')).toHaveLength(21)
  })
})
