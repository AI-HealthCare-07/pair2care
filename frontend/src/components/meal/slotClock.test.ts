// frontend/src/components/meal/slotClock.test.ts
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { slotChange } from './mealSlots'
import { msUntilNextSlot, watchSlotClock } from './slotClock'

const kst = (time: string) => new Date(`2026-12-16T${time}+09:00`)

describe('msUntilNextSlot (다음 끼니까지)', () => {
  it('점심 11시, 저녁 16시, 다음 날 0시까지 남은 시간', () => {
    expect(msUntilNextSlot(kst('10:59:50'))).toBe(10_000)
    expect(msUntilNextSlot(kst('11:00:00'))).toBe(5 * 3_600_000)
    expect(msUntilNextSlot(kst('15:59:59'))).toBe(1000)
    expect(msUntilNextSlot(kst('23:59:00'))).toBe(60_000)
  })
})

describe('watchSlotClock (화면을 열어 둔 채 끼니가 넘어감, #707 CodeRabbit)', () => {
  let doc: EventTarget & { visibilityState: string }

  beforeEach(() => {
    vi.useFakeTimers()
    doc = Object.assign(new EventTarget(), { visibilityState: 'visible' })
    vi.stubGlobal('document', doc)
    vi.stubGlobal('window', {
      setTimeout: (run: () => void, ms: number) => setTimeout(run, ms),
      clearTimeout: (timer?: ReturnType<typeof setTimeout>) => clearTimeout(timer),
    })
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.useRealTimers()
  })

  it('10:59에 열어 둔 화면도 11시가 되면 점심, 16시가 되면 저녁을 고를 수 있음', () => {
    vi.setSystemTime(kst('10:59:00'))
    let now = new Date()
    const stop = watchSlotClock((next) => (now = next))
    const isBlocked = (slot: '점심' | '저녁') => slotChange('2026-12-16T08:00:00+09:00', slot, now).blocked !== undefined

    vi.advanceTimersByTime(50_000)
    expect(isBlocked('점심')).toBe(true)
    vi.advanceTimersByTime(12_000)
    expect(isBlocked('점심')).toBe(false)
    expect(isBlocked('저녁')).toBe(true)
    vi.advanceTimersByTime(5 * 3_600_000)
    expect(isBlocked('저녁')).toBe(false)
    stop()
  })

  it('타이머가 멈춰 있던 화면으로 돌아오면 지금 시각으로 맞춤', () => {
    vi.setSystemTime(kst('10:59:00'))
    const onChange = vi.fn()
    const stop = watchSlotClock(onChange)
    vi.setSystemTime(kst('12:00:00')) // 타이머는 흐르지 않음
    doc.visibilityState = 'hidden'
    doc.dispatchEvent(new Event('visibilitychange'))
    expect(onChange).not.toHaveBeenCalled()
    doc.visibilityState = 'visible'
    doc.dispatchEvent(new Event('visibilitychange'))
    expect(onChange).toHaveBeenCalledWith(kst('12:00:00'))
    stop()
  })

  it('화면을 떠나면 타이머와 이벤트를 정리함', () => {
    vi.setSystemTime(kst('10:59:00'))
    const onChange = vi.fn()
    watchSlotClock(onChange)()
    vi.advanceTimersByTime(3_600_000)
    doc.dispatchEvent(new Event('visibilitychange'))
    expect(onChange).not.toHaveBeenCalled()
    expect(vi.getTimerCount()).toBe(0)
  })
})
