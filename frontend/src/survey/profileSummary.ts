// frontend/src/survey/profileSummary.ts
// S-27 마이 "내 건강 정보" : 최근 설문(3-2)을 사람이 읽는 글로. 가입할 때 뭐라고 답했는지 볼 곳이 없었음 (12/10)
// 보기 문구는 설문 문항 상수(definition.ts, 기록 탭 "달라진 응답"과 같은 출처). 서버가 채운 8, 888도 글로 바꿈

import type { HealthProfile } from '../api/healthProfiles'
import { NOT_APPLICABLE_LABEL } from '../records/riskTrend'
import { SURVEY_DEFINITION_ONBOARDING } from './definition'
import type { Gender, Question } from './types'

export interface ProfileRow {
  name: string
  value: string
}

const NOT_APPLICABLE = 8 // 건너뛴 보기 문항 (보기에 없으면)
const NOT_APPLICABLE_NUMBER = 888 // 건너뛴 숫자 문항
const YES = 1

const question = (field: string) => SURVEY_DEFINITION_ONBOARDING.questions.find((q) => q.field === field)

/** 답 하나를 설문 보기 문구로. 숫자는 단위를 붙임 */
export function answerText(q: Question, value: HealthProfile[string] | undefined): string {
  if (value === null || value === undefined) return '응답 없음'
  const option = q.options?.find((o) => o.value === value)
  if (option) return option.label
  if (value === NOT_APPLICABLE && NOT_APPLICABLE_LABEL[q.field]) return NOT_APPLICABLE_LABEL[q.field]
  if (value === NOT_APPLICABLE || value === NOT_APPLICABLE_NUMBER) return '해당 없음'
  return `${value}${q.unit ?? ''}`
}

function text(profile: HealthProfile, field: string): string {
  const q = question(field)
  return q ? answerText(q, profile[field]) : '응답 없음'
}

/** 한눈에 볼 다섯 줄 : 키와 몸무게(BMI), 진단받은 병, 가족력, 흡연, 음주 */
export function profileSummary(profile: HealthProfile): ProfileRow[] {
  const height = Number(profile.height_cm)
  const weight = Number(profile.weight_kg)
  const bmi = height > 0 && weight > 0 ? (weight / (height / 100) ** 2).toFixed(1) : null
  const diagnosed = [
    profile.is_hypertension_diagnosed === true && '고혈압',
    profile.is_diabetes_diagnosed === true && '당뇨',
  ].filter(Boolean)
  const familyOf = (disease: 'diabetes' | 'hypertension') =>
    ['father', 'mother', 'sibling'].some((who) => profile[`${who}_${disease}_history`] === YES)
  const family = [familyOf('diabetes') && '당뇨', familyOf('hypertension') && '고혈압'].filter(Boolean)
  return [
    { name: '키, 몸무게', value: `${text(profile, 'height_cm')}, ${text(profile, 'weight_kg')}${bmi ? ` (BMI ${bmi})` : ''}` },
    { name: '진단받은 병', value: diagnosed.length ? diagnosed.join(', ') : '없음' },
    { name: '가족력', value: family.length ? family.join(', ') : '없음' },
    { name: '흡연', value: text(profile, 'smoking_current') },
    { name: '음주', value: text(profile, 'alcohol_frequency') },
  ]
}

/** 전체 답 (내 성별에 묻지 않는 문항은 뺌) */
export function profileAnswers(profile: HealthProfile, gender: Gender | null): ProfileRow[] {
  return SURVEY_DEFINITION_ONBOARDING.questions
    .filter((q) => !q.only_for || q.only_for === gender)
    .map((q) => ({ name: (gender && q.text_by_gender?.[gender]) || q.text, value: answerText(q, profile[q.field]) }))
}
