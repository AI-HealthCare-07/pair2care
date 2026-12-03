// frontend/src/survey/loadSurvey.test.ts
// 설문 화면이 처음 불러오는 것 (3-6 문항 + 3-2 최근 설문): 종류마다 무엇이 필수인지

import { describe, expect, it, vi } from 'vitest'
import { ApiError } from '../api/client'
import type { HealthProfile } from '../api/healthProfiles'
import { SURVEY_DEFINITION_ONBOARDING as DEF } from './definition'
import { loadSurvey, type SurveySource } from './loadSurvey'
import type { SurveyKind } from './types'

const PROFILE = { id: 7 } as unknown as HealthProfile
const REQUIRED = new ApiError(409, '가입 설문을 먼저 해 주세요.', 'ONBOARDING_REQUIRED')
const NO_SURVEY = new ApiError(404, '아직 설문 기록이 없어요.')

// ms 뒤에 실패하는 요청 (어느 응답이 먼저 오는지 정하려고)
function rejectLater<T>(err: unknown, ms: number): Promise<T> {
  return new Promise((_, reject) => setTimeout(() => reject(err), ms))
}

function source(overrides: Partial<SurveySource> = {}): SurveySource {
  return {
    getSurveyDefinition: vi.fn((kind: SurveyKind) => Promise.resolve({ ...DEF, kind })),
    getLatestHealthProfile: vi.fn(() => Promise.resolve(PROFILE)),
    ...overrides,
  }
}

describe('loadSurvey', () => {
  it('가입 설문은 3-6 문항만 받고 3-2는 부르지 않음', async () => {
    const src = source()
    const { def, latest } = await loadSurvey('ONBOARDING', src)
    expect(def.kind).toBe('ONBOARDING')
    expect(latest).toBeNull()
    expect(src.getSurveyDefinition).toHaveBeenCalledWith('ONBOARDING')
    expect(src.getLatestHealthProfile).not.toHaveBeenCalled()
  })

  it('고치기는 kind EDIT 문항과 최근 설문을 같이 받음', async () => {
    const src = source()
    const { def, latest } = await loadSurvey('EDIT', src)
    expect(def.kind).toBe('EDIT')
    expect(latest).toBe(PROFILE)
    expect(src.getSurveyDefinition).toHaveBeenCalledWith('EDIT')
  })

  it('주간 재설문은 kind WEEKLY 문항과 최근 설문을 같이 받음', async () => {
    const { def, latest } = await loadSurvey('WEEKLY', source())
    expect(def.kind).toBe('WEEKLY')
    expect(latest).toBe(PROFILE)
  })

  it('문항을 못 받으면 상수로 대신하지 않고 실패 (세 종류 모두)', async () => {
    const failure = new ApiError(503, '잠시 후 다시 시도해 주세요.')
    for (const kind of ['ONBOARDING', 'EDIT', 'WEEKLY'] as const) {
      const src = source({ getSurveyDefinition: vi.fn(() => Promise.reject(failure)) })
      await expect(loadSurvey(kind, src)).rejects.toBe(failure)
    }
  })

  it('고치기는 최근 설문을 못 받으면 실패 (고칠 지난 답이 없음)', async () => {
    const failure = new ApiError(500, '서버 오류')
    const src = source({ getLatestHealthProfile: vi.fn(() => Promise.reject(failure)) })
    await expect(loadSurvey('EDIT', src)).rejects.toBe(failure)
  })

  it('주간 재설문은 최근 설문을 못 받아도 빈 답으로 진행', async () => {
    const src = source({ getLatestHealthProfile: vi.fn(() => Promise.reject(new ApiError(500, '서버 오류'))) })
    const { def, latest } = await loadSurvey('WEEKLY', src)
    expect(def.kind).toBe('WEEKLY')
    expect(latest).toBeNull()
  })

  it('고치기·주간 설문 문항의 409 ONBOARDING_REQUIRED는 그대로 던져 화면이 가입 설문으로 보냄', async () => {
    const required = new ApiError(409, '가입 설문을 먼저 해 주세요.', 'ONBOARDING_REQUIRED')
    for (const kind of ['EDIT', 'WEEKLY'] as const) {
      const src = source({ getSurveyDefinition: vi.fn(() => Promise.reject(required)) })
      await expect(loadSurvey(kind, src)).rejects.toBe(required)
    }
  })

  it('가입 설문 전: 3-2 404가 3-6 409보다 먼저 와도 409 ONBOARDING_REQUIRED (#242 리뷰)', async () => {
    for (const kind of ['EDIT', 'WEEKLY'] as const) {
      const src = source({
        getSurveyDefinition: vi.fn(() => rejectLater<never>(REQUIRED, 20)),
        getLatestHealthProfile: vi.fn(() => Promise.reject(NO_SURVEY)),
      })
      await expect(loadSurvey(kind, src)).rejects.toBe(REQUIRED)
    }
  })

  it('3-2 404만 와도 가입 설문 전으로 봄 (주간도 빈 답으로 진행하지 않음)', async () => {
    for (const kind of ['EDIT', 'WEEKLY'] as const) {
      const src = source({ getLatestHealthProfile: vi.fn(() => Promise.reject(NO_SURVEY)) })
      await expect(loadSurvey(kind, src)).rejects.toMatchObject({ status: 409, code: 'ONBOARDING_REQUIRED' })
    }
  })

  it('3-6이 다른 이유로 실패해도 3-2가 404면 가입 설문 전이 먼저', async () => {
    const src = source({
      getSurveyDefinition: vi.fn(() => Promise.reject(new ApiError(503, '잠시 후 다시 시도해 주세요.'))),
      getLatestHealthProfile: vi.fn(() => Promise.reject(NO_SURVEY)),
    })
    await expect(loadSurvey('EDIT', src)).rejects.toMatchObject({ status: 409, code: 'ONBOARDING_REQUIRED' })
  })
})
