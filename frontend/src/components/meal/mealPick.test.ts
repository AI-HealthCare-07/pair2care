import { describe, expect, it } from 'vitest'
import { PICK_FROM_LIST_HINT, saveState } from './mealPick'

describe('saveState', () => {
  it('검색창이 열려 있으면 저장을 막고 목록에서 고르라고 안내함', () => {
    expect(saveState({ searching: true })).toEqual({ disabled: true, hint: PICK_FROM_LIST_HINT })
    expect(PICK_FROM_LIST_HINT).toBe('목록에서 음식을 골라야 계산할 수 있어요')
  })

  it('검색을 닫으면 다시 저장할 수 있고 안내가 사라짐', () => {
    expect(saveState({ searching: false })).toEqual({ disabled: false, hint: null })
  })
})
