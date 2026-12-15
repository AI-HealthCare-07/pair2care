// frontend/src/components/meal/mealPick.ts
// 음식 고르기(S-22) 저장 버튼 상태. 직접 검색 중에는 이전에 고른 후보로 저장되지 않게 막음

export const PICK_FROM_LIST_HINT = '목록에서 음식을 골라야 계산할 수 있어요'

export interface SaveState {
  disabled: boolean
  hint: string | null
}

/** 검색창이 열려 있으면 검색 결과에서 고르기 전까지 저장을 막음 (닫으면 원래 선택으로 다시 저장 가능) */
export function saveState({ searching }: { searching: boolean }): SaveState {
  return searching ? { disabled: true, hint: PICK_FROM_LIST_HINT } : { disabled: false, hint: null }
}
