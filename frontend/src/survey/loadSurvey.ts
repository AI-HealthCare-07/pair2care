// frontend/src/survey/loadSurvey.ts
// 설문 화면이 처음 필요한 것을 불러오는 규칙 (api.md 3-6 문항 정의 + 3-2 최근 설문). 세 종류 모두 문항은 서버에서 (프론트 상수 안 씀)
//  - ONBOARDING: 문항만 (처음 하는 설문이라 3-2가 없음)
//  - EDIT: 문항 + 3-2로 미리 채우기. 고치려면 지난 답이 꼭 필요해서 3-2 실패도 실패로 봄
//  - WEEKLY: 문항 + 3-2. 미리 채우기는 없어도 되니 3-2 실패는 빈 답으로 진행
// 문항 정의가 실패하면 상수로 대신하지 않고 호출한 쪽이 "다시 시도"를 보여 줌 (상수는 서버와 어긋날 수 있음, 결정 7번)

import type { HealthProfile } from '../api/healthProfiles'
import type { SurveyDefinition, SurveyKind } from './types'

export interface SurveySource {
  getSurveyDefinition(kind: SurveyKind): Promise<SurveyDefinition>
  getLatestHealthProfile(): Promise<HealthProfile>
}

export interface LoadedSurvey {
  def: SurveyDefinition
  latest: HealthProfile | null // 미리 채울 최근 설문 (ONBOARDING·불러오지 못한 WEEKLY는 null)
}

export async function loadSurvey(kind: SurveyKind, source: SurveySource): Promise<LoadedSurvey> {
  if (kind === 'ONBOARDING') return { def: await source.getSurveyDefinition(kind), latest: null }
  const latest = kind === 'WEEKLY' ? source.getLatestHealthProfile().catch(() => null) : source.getLatestHealthProfile()
  const [def, profile] = await Promise.all([source.getSurveyDefinition(kind), latest])
  return { def, latest: profile }
}
