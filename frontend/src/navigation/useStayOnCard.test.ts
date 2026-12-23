import { NavigationType } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { shouldStay } from './useStayOnCard'

describe('shouldStay', () => {
  it('링크로 오거나 푸시로 새로 열면 카드로 내려감', () => {
    expect(shouldStay('#cheer', 'cheer', NavigationType.Push, 'abc')).toBe(true)
    expect(shouldStay('#cheer', 'cheer', NavigationType.Pop, 'default')).toBe(true)
  })

  it('뒤로 가기거나 다른 주소면 그대로 둠', () => {
    expect(shouldStay('#cheer', 'cheer', NavigationType.Pop, 'abc')).toBe(false)
    expect(shouldStay('', 'cheer', NavigationType.Push, 'abc')).toBe(false)
  })
})
