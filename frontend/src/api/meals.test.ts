// frontend/src/api/meals.test.ts
// 식단 API가 서버에 아직 없을 때(404) 화면을 "준비 중"으로 바꾸는 판정, 서버 기본 오류 문구 바꾸기, 10-1·10-6 응답 타입

import { beforeEach, describe, expect, expectTypeOf, it, vi } from 'vitest'
import { apiFetch } from './client'
import { MealApiError, isMealFeatureMissing, listFoods, listMeals, uploadMeal } from './meals'
import type { MealStatus, MealTaskResponse } from './meals'

vi.mock('./client', async (importOriginal) => ({ ...(await importOriginal<typeof import('./client')>()), apiFetch: vi.fn() }))

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

async function errorOf(promise: Promise<unknown>): Promise<MealApiError> {
  try {
    await promise
  } catch (err) {
    if (err instanceof MealApiError) return err
  }
  throw new Error('MealApiError가 나지 않음')
}

describe('isMealFeatureMissing', () => {
  it('404면 식단 API가 아직 없는 것으로 봄', () => {
    expect(isMealFeatureMissing(new MealApiError(404, 'Not Found'))).toBe(true)
  })

  it('405는 준비 중으로 보지 않음 (12/15 운영: POST /meals는 되고 10-3 GET 목록만 405라, 올리기까지 막히면 안 됨)', () => {
    expect(isMealFeatureMissing(new MealApiError(405, 'Method Not Allowed'))).toBe(false)
  })

  it('다른 상태 코드나 일반 오류는 준비 중이 아님', () => {
    expect(isMealFeatureMissing(new MealApiError(503, '잠시 후 다시 시도해 주세요.'))).toBe(false)
    expect(isMealFeatureMissing(new MealApiError(422, '형식 오류'))).toBe(false)
    expect(isMealFeatureMissing(new Error('network'))).toBe(false)
    expect(isMealFeatureMissing(null)).toBe(false)
  })
})

describe('서버 오류 문구', () => {
  beforeEach(() => {
    vi.mocked(apiFetch).mockReset()
  })

  it('분석 등록만 실패한 503은 이미 생긴 기록 번호를 같이 줌. 다른 오류에는 없음', async () => {
    const image = new File(['x'], 'a.jpg', { type: 'image/jpeg' })
    vi.mocked(apiFetch).mockResolvedValueOnce(jsonResponse(503, { detail: '작업을 시작하지 못했어요.', code: 'MEAL_QUEUE_FAILED', meal_id: 7 }))
    expect((await errorOf(uploadMeal(image))).savedMealId).toBe(7)
    vi.mocked(apiFetch).mockResolvedValueOnce(jsonResponse(503, { detail: '지금 사진을 올리는 사람이 많아요.' }))
    expect((await errorOf(uploadMeal(image))).savedMealId).toBeUndefined()
  })

  it('FastAPI 기본 영어 문구(Not Found)는 화면에 그대로 보이지 않고 준비 중 문구로 바뀜 (10-8 없을 때)', async () => {
    vi.mocked(apiFetch).mockResolvedValue(jsonResponse(404, { detail: 'Not Found' }))
    const err = await errorOf(listFoods())
    expect(err.status).toBe(404)
    expect(err.message).toBe('아직 준비 중인 기능이에요. 조금만 기다려 주세요.')
  })

  it('Method Not Allowed도 준비 중 문구로 바뀜 (10-3 없을 때)', async () => {
    vi.mocked(apiFetch).mockResolvedValue(jsonResponse(405, { detail: 'Method Not Allowed' }))
    const err = await errorOf(listMeals('2026-12-15'))
    expect(err.message).toBe('아직 준비 중인 기능이에요. 조금만 기다려 주세요.')
  })

  it('다른 영어 기본 문구(Internal Server Error)는 기본 문구로 바뀜', async () => {
    vi.mocked(apiFetch).mockResolvedValue(jsonResponse(500, { detail: 'Internal Server Error' }))
    const err = await errorOf(listFoods())
    expect(err.message).toBe('요청을 처리하지 못했어요.')
  })

  it('서버가 쓴 한글 문구는 그대로 보여 줌', async () => {
    vi.mocked(apiFetch).mockResolvedValue(jsonResponse(404, { detail: '식단을 찾을 수 없어요.' }))
    const err = await errorOf(listFoods())
    expect(err.message).toBe('식단을 찾을 수 없어요.')
  })
})

describe('uploadMeal', () => {
  const photo = new File(['x'], 'meal.jpg', { type: 'image/jpeg' })
  const sentForm = () => vi.mocked(apiFetch).mock.calls[0][1]?.body as FormData

  beforeEach(() => {
    vi.mocked(apiFetch).mockReset()
    vi.mocked(apiFetch).mockResolvedValue(jsonResponse(202, { meal_id: 1, task_id: 't', status: 'PENDING' }))
  })

  it('먹은 시각이 있으면 eaten_at으로 보냄', async () => {
    await uploadMeal(photo, '2026-12-16T12:30:00+09:00')
    expect(sentForm().get('eaten_at')).toBe('2026-12-16T12:30:00+09:00')
  })

  it('먹은 시각이 없으면 eaten_at을 안 보냄 (서버가 지금으로 저장)', async () => {
    await uploadMeal(photo)
    expect(sentForm().has('eaten_at')).toBe(false)
  })
})

describe('MealTaskResponse', () => {
  it('202 status는 PENDING 말고 지금 상태도 받는다 (api.md 10-1, 워커가 먼저 가져간 경우)', () => {
    // tsc가 검사하는 타입 테스트 (vitest 실행으로는 늘 통과)
    expectTypeOf<MealTaskResponse['status']>().toEqualTypeOf<MealStatus>()
  })
})
