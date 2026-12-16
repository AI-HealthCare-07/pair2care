// frontend/src/components/meal/mealRetry.ts
// S-22 분석 실패(C-02) 상태 · api.md 10-6
//  - 다시 분석은 FAILED이고 음식을 안 골랐고 3번 전일 때만
//  - 음식을 고른 FAILED는 숨김 (12/11): 서버는 받아 주지만, 다시 분석하면 저장한 식단이 분석 중으로 돌아가 헷갈림 (화면 결정)
//  - 우선순위: 음식 고름 > 3번 다 씀 > 다시 분석 가능

import type { MealDetail } from '../../api/meals'

export const MAX_RETRY = 3 // api.md 10-6: retry_count 3 이상이면 429

export type RetryState = 'RETRY' | 'PICKED' | 'LIMIT'

export function retryState(meal: Pick<MealDetail, 'status' | 'retry_count' | 'food'>): RetryState | null {
  if (meal.status !== 'FAILED') return null
  if (meal.food) return 'PICKED'
  return meal.retry_count < MAX_RETRY ? 'RETRY' : 'LIMIT'
}

const RETRY_MESSAGE: Record<RetryState, string> = {
  RETRY: '다시 분석하거나, 목록에서 직접 골라 주세요.',
  LIMIT: '분석은 3번까지 할 수 있어요. 직접 골라 주세요.',
  PICKED: '고른 음식으로 기록했어요. 다른 음식이면 아래에서 바꿔 주세요.', // 제목이 이미 "분석하지 못했어요"라 반복 안 함
}

/** 음식 검색 API(10-8)가 아직 없으면 직접 고를 방법이 없어서 그 말을 뺌 */
const RETRY_MESSAGE_NO_SEARCH: Record<RetryState, string> = {
  RETRY: '다시 분석해 주세요.',
  LIMIT: '분석은 3번까지 할 수 있어요.',
  PICKED: '고른 음식으로 기록했어요.',
}

/** 실패 카드 설명 한 줄 */
export function retryMessage(state: RetryState, isSearchMissing: boolean): string {
  return (isSearchMissing ? RETRY_MESSAGE_NO_SEARCH : RETRY_MESSAGE)[state]
}
