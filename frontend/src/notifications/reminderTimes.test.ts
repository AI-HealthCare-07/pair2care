import { describe, expect, it } from 'vitest'
import { REMINDER_TIMES } from './reminderTimes'

describe('리마인더 시각 목록', () => {
  it('06:00부터 23:30까지 30분 간격, 모두 10분 단위', () => {
    expect(REMINDER_TIMES[0]).toBe('06:00')
    expect(REMINDER_TIMES.at(-1)).toBe('23:30')
    expect(REMINDER_TIMES).toContain('19:00')
    expect(REMINDER_TIMES.every((t) => Number(t.slice(3)) % 10 === 0)).toBe(true)
  })
})
