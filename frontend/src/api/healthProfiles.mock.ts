// frontend/src/api/healthProfiles.mock.ts
// 3-1 저장 구현 전에 설문 화면을 만들 때 쓰는 가짜 API (healthProfiles.ts와 함수 이름·시그니처가 같음).
// 응답 모양은 api.md 3-1 예시와 같고, 예측 점수는 고정값(가짜). 진단 "예"·임신 규칙은 서버 규칙을 흉내 냄.

import { ApiError } from './client'
import { setMockWeeklySurveyDone } from './dashboard'
import type { CreateHealthProfileResponse, Disease, HealthProfile, Prediction } from './healthProfiles'
import { SURVEY_DEFINITION_ONBOARDING } from '../survey/definition'
import type { HealthProfileRequest, SurveyDefinition, SurveyKind } from '../survey/types'

const wait = (ms = 250) => new Promise<void>((resolve) => setTimeout(resolve, ms))
const clone = <T>(v: T): T => JSON.parse(JSON.stringify(v)) as T

let nextError: ApiError | null = null
let lastProfile: HealthProfile | null = null // 마지막 저장 값 (3-2 흉내). 저장 전엔 아래 기본값

/** 다음 저장 요청 한 번만 이 에러로 실패시킴 (409·400 처리 화면 확인용). null이면 해제 */
export function setMockSurveyError(err: ApiError | null) {
  nextError = err
}

// 재설문에서 묻는 문항(survey-mapping.md "재설문: 물음")과 13·16번 ask_when_applicable 예시
const WEEKLY_ASKED = new Set([2, 3, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21])

export async function getSurveyDefinition(kind: SurveyKind): Promise<SurveyDefinition> {
  await wait()
  const base = clone(SURVEY_DEFINITION_ONBOARDING)
  if (kind === 'ONBOARDING') return base
  if (kind === 'EDIT') return { ...base, kind: 'EDIT' } // 3-6: EDIT는 가입 설문과 같은 21문항
  return {
    ...base,
    kind: 'WEEKLY',
    questions: base.questions
      .filter((q) => WEEKLY_ASKED.has(q.no))
      .map((q) => (q.no === 13 || q.no === 16 ? { ...q, ask_when_applicable: true } : q)),
  }
}

export async function postHealthProfile(body: HealthProfileRequest): Promise<CreateHealthProfileResponse> {
  await wait()
  if (nextError) {
    const err = nextError
    nextError = null
    throw err
  }
  if (body.survey_version !== SURVEY_DEFINITION_ONBOARDING.survey_version) {
    throw new ApiError(409, '설문 문항이 바뀌었어요. 다시 불러올게요.', 'SURVEY_VERSION_MISMATCH')
  }

  // 서버가 채우는 값(건너뛰기 코드)을 흉내: alcohol → 8, smoking → 8 / 888
  // WEEKLY는 안 묻는 문항(키, 가족력, ask_when_applicable false)을 직전 행에서 복사 (허리둘레는 복사 안 함)
  const previous: Record<string, unknown> = body.kind === 'WEEKLY' ? { ...(await getLatestHealthProfile()) } : {}
  const sent = Object.fromEntries(Object.entries(body).filter(([field, value]) => value !== null || field === 'waist_cm'))
  const profile = body.kind === 'WEEKLY' ? ({ ...previous, ...sent } as HealthProfileRequest) : { ...body }
  if (body.alcohol_ever === 1) {
    profile.alcohol_frequency = 8
    profile.alcohol_amount = 8
    profile.binge_frequency = 8
  } else if (body.alcohol_frequency === 1) {
    profile.alcohol_amount = 8
    profile.binge_frequency = 8
  }
  if (body.smoking_lifetime === 3) {
    profile.smoking_current = 8
    profile.cigarettes_per_day = 888
  } else if (body.smoking_current === 3) {
    profile.cigarettes_per_day = 888
  }

  const managed: Disease[] = []
  if (body.is_hypertension_diagnosed === true) managed.push('HYPERTENSION')
  if (body.is_diabetes_diagnosed === true) managed.push('DIABETES')
  const pregnant = body.is_pregnant === true

  const all: Prediction[] = [
    { id: 51, disease: 'DIABETES', method: 'MODEL', score: 34, level: 'CAUTION' },
    { id: 52, disease: 'HYPERTENSION', method: 'MODEL', score: 21, level: 'LOW' },
  ]
  lastProfile = { ...profile, id: 31, created_at: new Date().toISOString() }
  if (body.kind === 'WEEKLY' || body.kind === 'ONBOARDING') setMockWeeklySurveyDone(true) // 7-3 weekly_survey_done 흉내 (EDIT는 안 셈)
  return {
    health_profile: lastProfile,
    predictions: pregnant ? [] : all.filter((p) => !managed.includes(p.disease)),
    managed_diseases: managed,
    skipped_reason: pregnant ? 'PREGNANT' : null,
    prediction_error: false,
  }
}

/** 3-2 최근 설문. 가짜 모드에서 저장한 적이 없으면 술·담배 안 하는 남성 기본값 (서버가 채운 8·888 포함) */
export async function getLatestHealthProfile(): Promise<HealthProfile> {
  await wait()
  if (lastProfile) return clone(lastProfile)
  return {
    id: 30,
    kind: 'ONBOARDING',
    survey_version: SURVEY_DEFINITION_ONBOARDING.survey_version,
    created_at: '2026-11-20T09:00:00+09:00',
    height_cm: 170.5,
    weight_kg: 68,
    waist_cm: null,
    father_diabetes_history: 0,
    mother_diabetes_history: 9,
    sibling_diabetes_history: 8,
    father_hypertension_history: 1,
    mother_hypertension_history: 0,
    sibling_hypertension_history: 8,
    alcohol_ever: 1,
    alcohol_frequency: 8,
    alcohol_amount: 8,
    binge_frequency: 8,
    smoking_lifetime: 3,
    smoking_current: 8,
    cigarettes_per_day: 888,
    heated_tobacco: 8,
    liquid_ecig: 8,
    is_hypertension_diagnosed: false,
    is_diabetes_diagnosed: false,
    is_pregnant: null,
  }
}
