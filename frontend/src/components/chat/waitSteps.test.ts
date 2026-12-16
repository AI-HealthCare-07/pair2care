import { describe, expect, it } from 'vitest'
import { CHAT_WAIT_STEPS } from './waitSteps'

describe('CHAT_WAIT_STEPS', () => {
  it('0초에 시작하고 시각이 늘어나는 순서', () => {
    expect(CHAT_WAIT_STEPS[0].afterMs).toBe(0)
    const times = CHAT_WAIT_STEPS.map((step) => step.afterMs)
    expect([...times].sort((a, b) => a - b)).toEqual(times)
  })

  it('기록 질문이 아닐 때도 맞게 "기록" 말을 쓰지 않음', () => {
    for (const step of CHAT_WAIT_STEPS) expect(step.text).not.toContain('기록')
  })
})
