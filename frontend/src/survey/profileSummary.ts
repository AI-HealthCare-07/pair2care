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
const UNKNOWN = 9 // 가족력 "모름"
const CURRENT_USE = [1, 2] // 매일, 가끔 (서버 features.py CURRENT_USE_CODES)

const question = (field: string) => SURVEY_DEFINITION_ONBOARDING.questions.find((q) => q.field === field)

/** 답 하나를 설문 보기 문구로. 숫자는 단위를 붙임 */
export function answerText(q: Question, value: HealthProfile[string] | undefined): string {
  if (value === null || value === undefined) return '응답 없음'
  const option = q.options?.find((o) => o.value === value)
  if (option) return option.label
  // 비해당은 보기 문항이면 8, 숫자 문항이면 888 (숫자 문항의 8은 "8개비" 같은 진짜 답, CodeRabbit 리뷰)
  if (q.options ? value === NOT_APPLICABLE : value === NOT_APPLICABLE_NUMBER) return NOT_APPLICABLE_LABEL[q.field] ?? '해당 없음'
  return `${value}${q.unit ?? ''}`
}

function text(profile: HealthProfile, field: string): string {
  const q = question(field)
  return q ? answerText(q, profile[field]) : '응답 없음'
}

/** 마이에서 긴 흡연 답이 "지금은 / 안 피움"으로 나뉘지 않게 읽기 좋은 곳에서 줄을 바꿈 (12/24 지연, 화면은 white-space: pre-line) */
export function breakSmoking(text: string): string {
  return text.replace('피웠으나 지금은', '피웠으나\n지금은').replace(', 궐련형', ',\n궐련형')
}

/** 흡연 한 줄 : 일반담배 답. 궐련형 전자담배를 지금 쓰면 같이 (v3부터 둘 다 흡연으로 계산, 12/16) */
function smokingText(profile: HealthProfile): string {
  const cigarette = text(profile, 'smoking_current')
  const heated = profile.heated_tobacco
  if (typeof heated !== 'number' || !CURRENT_USE.includes(heated)) return cigarette
  return `일반담배 ${cigarette}, 궐련형 전자담배 ${text(profile, 'heated_tobacco')}`
}

export interface ProfileSummary {
  height: string
  weight: string
  bmi: string | null
  diagnosed: string[] // 진단받은 병 ("당뇨")
  family: string[] // 가족력, 누가인지 같이 ("아버지, 어머니 당뇨"). 모르면 "모름"
  smoking: string
  drinking: string
}

const WHO = [
  ['father', '아버지'],
  ['mother', '어머니'],
  ['sibling', '형제자매'],
] as const

/** 한눈에 볼 요약 : 키, 몸무게, BMI는 숫자 타일로, 진단, 가족력, 흡연, 음주는 한 줄씩 */
export function profileSummary(profile: HealthProfile): ProfileSummary {
  const height = Number(profile.height_cm)
  const weight = Number(profile.weight_kg)
  const family = (['diabetes', 'hypertension'] as const).flatMap((disease) => {
    const who = WHO.filter(([key]) => profile[`${key}_${disease}_history`] === YES).map(([, name]) => name)
    return who.length ? [`${who.join(', ')} ${disease === 'diabetes' ? '당뇨' : '고혈압'}`] : []
  })
  // 있다고 답한 사람이 없고 모름이 하나라도 있으면 "없음"이 아니라 "모름" (12/24 성은)
  if (!family.length && WHO.some(([key]) => [`${key}_diabetes_history`, `${key}_hypertension_history`].some((field) => profile[field] === UNKNOWN)))
    family.push('모름')
  return {
    height: text(profile, 'height_cm'),
    weight: text(profile, 'weight_kg'),
    bmi: height > 0 && weight > 0 ? (weight / (height / 100) ** 2).toFixed(1) : null,
    diagnosed: [profile.is_hypertension_diagnosed === true && '고혈압', profile.is_diabetes_diagnosed === true && '당뇨'].filter(
      (name): name is string => Boolean(name),
    ),
    family,
    smoking: smokingText(profile),
    drinking: text(profile, 'alcohol_frequency'),
  }
}

export interface AnswerGroup {
  title: string
  rows: ProfileRow[]
}

// 전체 답은 질문 문장 대신 짧은 이름으로, 다섯 묶음 (문항 번호 순서 그대로)
export const ANSWER_GROUPS: { title: string; fields: [string, string][] }[] = [
  { title: '신체 정보', fields: [['height_cm', '키'], ['weight_kg', '몸무게'], ['waist_cm', '허리둘레']] },
  {
    title: '가족력',
    fields: [
      ['father_diabetes_history', '아버지 당뇨'],
      ['mother_diabetes_history', '어머니 당뇨'],
      ['sibling_diabetes_history', '형제자매 당뇨'],
      ['father_hypertension_history', '아버지 고혈압'],
      ['mother_hypertension_history', '어머니 고혈압'],
      ['sibling_hypertension_history', '형제자매 고혈압'],
    ],
  },
  {
    title: '음주',
    fields: [
      ['alcohol_ever', '마셔 본 적'],
      ['alcohol_frequency', '마시는 횟수'],
      ['alcohol_amount', '한 번에 마시는 양'],
      ['binge_frequency', '많이 마시는 날'],
    ],
  },
  {
    title: '흡연',
    fields: [
      ['smoking_lifetime', '일반담배 피운 양'],
      ['smoking_current', '지금 일반담배'],
      ['cigarettes_per_day', '하루 개비'],
      ['heated_tobacco', '궐련형 전자담배'],
      ['liquid_ecig', '액상형 전자담배'],
    ],
  },
  {
    title: '진단받은 병',
    fields: [
      ['is_hypertension_diagnosed', '고혈압 진단'],
      ['is_diabetes_diagnosed', '당뇨 진단'],
      ['is_pregnant', '임신 중'],
    ],
  },
]

/** 전체 답, 묶음별 (내 성별에 묻지 않는 문항은 뺌) */
export function profileAnswers(profile: HealthProfile, gender: Gender | null): AnswerGroup[] {
  return ANSWER_GROUPS.map((group) => ({
    title: group.title,
    rows: group.fields
      .map(([field, name]) => ({ q: question(field), name }))
      .filter(({ q }) => q && (!q.only_for || q.only_for === gender))
      .map(({ q, name }) => ({ name, value: answerText(q as Question, profile[(q as Question).field]) })),
  }))
}
