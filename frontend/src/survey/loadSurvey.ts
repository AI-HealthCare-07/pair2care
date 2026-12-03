// frontend/src/survey/loadSurvey.ts
// 설문 화면이 처음 필요한 것을 불러오는 규칙 (api.md 3-6 문항 정의 + 3-2 최근 설문). 세 종류 모두 문항은 서버에서 (프론트 상수 안 씀)
//  - ONBOARDING: 문항만 (처음 하는 설문이라 3-2가 없음)
//  - EDIT: 문항 + 3-2로 미리 채우기. 고치려면 지난 답이 꼭 필요해서 3-2 실패도 실패로 봄
//  - WEEKLY: 문항 + 3-2. 미리 채우기는 없어도 되니 3-2 실패는 빈 답으로 진행
// 문항 정의가 실패하면 상수로 대신하지 않고 호출한 쪽이 "다시 시도"를 보여 줌 (상수는 서버와 어긋날 수 있음, 결정 7번)
// 가입 설문 전이면 서버가 3-6은 409 ONBOARDING_REQUIRED, 3-2는 404("아직 설문 기록이 없어요")를 줌.
//   두 요청을 다 기다린 뒤 어느 쪽이 먼저 실패했든 409 ONBOARDING_REQUIRED 하나로 던짐 → 화면은 가입 설문으로 (#242 리뷰)

import { ApiError } from '../api/client'
import { surveyErrorAction, type HealthProfile } from '../api/healthProfiles'
import type { SurveyDefinition, SurveyKind } from './types'

export interface SurveySource {
  getSurveyDefinition(kind: SurveyKind): Promise<SurveyDefinition>
  getLatestHealthProfile(): Promise<HealthProfile>
}

export interface LoadedSurvey {
  def: SurveyDefinition
  latest: HealthProfile | null // 미리 채울 최근 설문 (ONBOARDING·불러오지 못한 WEEKLY는 null)
}

const ONBOARDING_REQUIRED = 'ONBOARDING_REQUIRED'

function isNoSurvey(err: unknown): err is ApiError {
  return err instanceof ApiError && err.status === 404 // 3-2: 설문이 없을 때만 404
}

export async function loadSurvey(kind: SurveyKind, source: SurveySource): Promise<LoadedSurvey> {
  if (kind === 'ONBOARDING') return { def: await source.getSurveyDefinition(kind), latest: null }
  const [def, latest] = await Promise.allSettled([source.getSurveyDefinition(kind), source.getLatestHealthProfile()])

  // 1. 가입 설문 전: 3-6 409가 있으면 그대로, 3-2 404만 있으면 같은 409로 바꿔서 (응답 순서와 상관없이)
  if (def.status === 'rejected' && def.reason instanceof ApiError && surveyErrorAction(def.reason) === 'GO_ONBOARDING')
    throw def.reason
  if (latest.status === 'rejected' && isNoSurvey(latest.reason))
    throw new ApiError(409, latest.reason.message, ONBOARDING_REQUIRED)
  // 2. 문항을 못 받으면 실패 (세 종류 모두)
  if (def.status === 'rejected') throw def.reason
  // 3. 최근 설문을 못 받으면 고치기는 실패, 주간은 빈 답으로
  if (latest.status === 'rejected') {
    if (kind === 'WEEKLY') return { def: def.value, latest: null }
    throw latest.reason
  }
  return { def: def.value, latest: latest.value }
}
