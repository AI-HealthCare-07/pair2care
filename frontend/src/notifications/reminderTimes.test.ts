import { describe, expect, it } from 'vitest'
import { REMINDER_TIMES, reminderTimeOptions } from './reminderTimes'

describe('리마인더 시각 목록', () => {
  it('06:00부터 23:30까지 30분 간격, 모두 10분 단위', () => {
    expect(REMINDER_TIMES[0]).toBe('06:00')
    expect(REMINDER_TIMES.at(-1)).toBe('23:30')
    expect(REMINDER_TIMES).toContain('19:00')
    expect(REMINDER_TIMES.every((t) => Number(t.slice(3)) % 10 === 0)).toBe(true)
  })
})

describe('reminderTimeOptions', () => {
  it('저장된 시각이 목록에 없으면 넣어서 정렬', () => {
    const options = reminderTimeOptions('19:10')
    expect(options).toContain('19:10')
    expect(options.indexOf('19:10')).toBe(options.indexOf('19:00') + 1)
  })
  it('목록에 있거나 없으면 그대로', () => {
    expect(reminderTimeOptions('19:00')).toBe(REMINDER_TIMES)
    expect(reminderTimeOptions(null)).toBe(REMINDER_TIMES)
  })
})
