// frontend/src/api/meals.test.ts
// 식단 API가 서버에 아직 없을 때(404) 화면을 "준비 중"으로 바꾸는 판정, 10-1·10-6 응답 타입

import { describe, expect, expectTypeOf, it } from 'vitest'
import { MealApiError, isMealFeatureMissing } from './meals'
import type { MealStatus, MealTaskResponse } from './meals'

describe('isMealFeatureMissing', () => {
  it('404면 식단 API가 아직 없는 것으로 봄', () => {
    expect(isMealFeatureMissing(new MealApiError(404, 'Not Found'))).toBe(true)
  })

  it('다른 상태 코드나 일반 오류는 준비 중이 아님', () => {
    expect(isMealFeatureMissing(new MealApiError(503, '잠시 후 다시 시도해 주세요.'))).toBe(false)
    expect(isMealFeatureMissing(new MealApiError(422, '형식 오류'))).toBe(false)
    expect(isMealFeatureMissing(new Error('network'))).toBe(false)
    expect(isMealFeatureMissing(null)).toBe(false)
  })
})

describe('MealTaskResponse', () => {
  it('202 status는 PENDING 말고 지금 상태도 받는다 (api.md 10-1, 워커가 먼저 가져간 경우)', () => {
    // tsc가 검사하는 타입 테스트 (vitest 실행으로는 늘 통과)
    expectTypeOf<MealTaskResponse['status']>().toEqualTypeOf<MealStatus>()
  })
})
