// frontend/src/components/meal/mealRetry.test.ts
// S-22 실패 상태 문구·다시 분석 버튼 (api.md 10-6, 음식 고른 FAILED는 다시 분석 숨김 12/11)
import { describe, expect, it } from 'vitest'
import type { MealDetail } from '../../api/meals'
import { retryState } from './mealRetry'

const meal = (status: MealDetail['status'], retry_count: number, hasFood: boolean): Pick<MealDetail, 'status' | 'retry_count' | 'food'> => ({
  status,
  retry_count,
  food: hasFood ? ({ id: 4 } as MealDetail['food']) : null,
})

describe('retryState', () => {
  it('FAILED가 아니면 null', () => {
    expect(retryState(meal('COMPLETED', 0, false))).toBeNull()
    expect(retryState(meal('PENDING', 1, false))).toBeNull()
  })
  it('음식을 안 골랐고 3번 전이면 RETRY, 3번이면 LIMIT', () => {
    expect(retryState(meal('FAILED', 0, false))).toBe('RETRY')
    expect(retryState(meal('FAILED', 2, false))).toBe('RETRY')
    expect(retryState(meal('FAILED', 3, false))).toBe('LIMIT')
  })
  it('음식을 골랐으면 횟수와 상관없이 PICKED (다시 분석하면 저장한 식단이 분석 중으로 돌아가서)', () => {
    expect(retryState(meal('FAILED', 0, true))).toBe('PICKED')
    expect(retryState(meal('FAILED', 3, true))).toBe('PICKED')
  })
})
