import { describe, expect, it } from 'vitest'
import { firstToCheck, uncheckedConfirmText } from './needsCheck'

describe('needsCheck', () => {
  it('화면 위에서부터 첫 확인 칸 (날짜가 맨 위, 다음은 칸 순서)', () => {
    expect(firstToCheck(new Set(['fasting_glucose', 'systolic_bp']))).toBe('systolic_bp')
    expect(firstToCheck(new Set(['fasting_glucose', 'checked_on']))).toBe('checked_on')
    expect(firstToCheck(new Set())).toBeNull()
  })

  it('저장 전 확인 문구', () => {
    expect(uncheckedConfirmText(2)).toBe('확인 안 한 칸이 2개 있어요. 이대로 저장할까요?')
  })
})
