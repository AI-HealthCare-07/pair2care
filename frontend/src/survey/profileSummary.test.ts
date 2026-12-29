import { describe, expect, it } from 'vitest'
import type { HealthProfile } from '../api/healthProfiles'
import { breakSmoking, profileAnswers, profileSummary } from './profileSummary'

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
  it('키, 몸무게, BMI, 진단받은 병, 누가인지 붙은 가족력, 건너뛴 8은 글로', () => {
    expect(profileSummary(base)).toEqual({
      height: '200cm',
      weight: '300kg',
      bmi: '75.0',
      diagnosed: ['당뇨'],
      family: ['아버지 당뇨'],
      smoking: '매일',
      drinking: '마셔 본 적 없음',
    })
  })

  it('진단, 가족력이 없으면 빈 목록, 가족력은 여러 명이면 같이', () => {
    const none = profileSummary({ ...base, is_diabetes_diagnosed: false, father_diabetes_history: 0, father_hypertension_history: 0 })
    expect([none.diagnosed, none.family]).toEqual([[], []])
    const both = profileSummary({ ...base, mother_diabetes_history: 1, father_hypertension_history: 1 })
    expect(both.family).toEqual(['아버지, 어머니 당뇨', '아버지 고혈압'])
  })

  it('가족력에 있다는 답 없이 모름이 있으면 "없음"이 아니라 "모름"', () => {
    expect(profileSummary({ ...base, father_diabetes_history: 0 }).family).toEqual(['모름'])
    const allUnknown = Object.fromEntries(Object.keys(base).filter((key) => key.endsWith('_history')).map((key) => [key, 9]))
    expect(profileSummary({ ...base, ...allUnknown }).family).toEqual(['모름'])
  })

  it('흡연 : 궐련형 전자담배를 지금 쓰면 같이 보여 줌 (v3), 안 쓰거나 과거면 일반담배 답만', () => {
    expect(profileSummary({ ...base, smoking_current: 8, heated_tobacco: 1 }).smoking).toBe('일반담배 피운 적 없음, 궐련형 전자담배 매일')
    expect(profileSummary({ ...base, smoking_current: 3, heated_tobacco: 2 }).smoking).toBe('일반담배 과거엔 피웠으나 지금은 안 피움, 궐련형 전자담배 가끔')
    expect(profileSummary({ ...base, heated_tobacco: 3 }).smoking).toBe('매일')
    expect(profileSummary({ ...base, heated_tobacco: 8 }).smoking).toBe('매일')
  })

  it('긴 흡연 답은 "피웠으나" 뒤와 궐련형 앞에서 줄을 바꾸고, 짧은 답은 그대로', () => {
    const past = profileSummary({ ...base, smoking_current: 3, heated_tobacco: 2 }).smoking
    expect(breakSmoking(past)).toBe('일반담배 과거엔 피웠으나\n지금은 안 피움,\n궐련형 전자담배 가끔')
    expect(breakSmoking('매일')).toBe('매일')
  })
})

describe('profileAnswers (전체 답)', () => {
  const flat = (gender: 'MALE' | 'FEMALE') => profileAnswers(base, gender).flatMap((group) => group.rows)

  it('다섯 묶음, 남성은 임신 문항 빼고 20개, 888은 "해당 없음", 없는 값은 "응답 없음"', () => {
    expect(profileAnswers(base, 'MALE').map((group) => group.title)).toEqual(['신체 정보', '가족력', '음주', '흡연', '진단받은 병'])
    const rows = flat('MALE')
    expect(rows).toHaveLength(20)
    expect(rows.find((r) => r.name === '하루 개비')?.value).toBe('해당 없음')
    expect(rows.find((r) => r.name === '허리둘레')?.value).toBe('응답 없음')
  })

  it('숫자 문항의 8은 진짜 답 (하루 8개비), 비해당은 888만', () => {
    const rows = profileAnswers({ ...base, cigarettes_per_day: 8 }, 'MALE').flatMap((group) => group.rows)
    expect(rows.find((r) => r.name === '하루 개비')?.value).toBe('8개비')
  })

  it('여성은 임신 문항까지 21개', () => {
    expect(flat('FEMALE')).toHaveLength(21)
  })
})
