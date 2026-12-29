// frontend/src/navigation/historyState.test.ts
import { describe, expect, it } from 'vitest'
import { hasPreviousEntry, withoutRouteState } from './historyState'

describe('hasPreviousEntry (#275: 새 탭에서 만들기를 바로 열면 앞 화면이 없음)', () => {
  it('idx가 1 이상이면 앞 화면이 있음', () => {
    expect(hasPreviousEntry({ usr: null, key: 'a1', idx: 2 })).toBe(true)
  })

  it('idx 0, 값이 없거나 이상하면 앞 화면 없음', () => {
    expect(hasPreviousEntry({ usr: null, key: 'a1', idx: 0 })).toBe(false)
    expect(hasPreviousEntry(null)).toBe(false)
    expect(hasPreviousEntry({ key: 'a1' })).toBe(false)
  })
})

describe('withoutRouteState (#275: 109 안내는 새로고침하면 다시 안 뜸)', () => {
  it('usr만 비우고 key, idx는 그대로', () => {
    expect(withoutRouteState({ usr: { crisis_notice: {} }, key: 'a1', idx: 2 })).toEqual({ usr: null, key: 'a1', idx: 2 })
  })

  it('비울 게 없으면 null', () => {
    expect(withoutRouteState({ usr: null, key: 'a1', idx: 2 })).toBeNull()
    expect(withoutRouteState(null)).toBeNull()
  })
})
