import { NavigationType } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { shouldStay, stayOnCard } from './useStayOnCard'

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

describe('stayOnCard (늦게 뜬 카드에 밀리지 않음, #684 CodeRabbit)', () => {
  const scrollIntoView = vi.fn()
  let isWatching = false
  let resize = () => {} // 위 카드가 떠서 화면 높이가 바뀜
  let win: EventTarget

  beforeEach(() => {
    vi.useFakeTimers()
    scrollIntoView.mockClear()
    win = Object.assign(new EventTarget(), {
      setTimeout: (run: () => void, ms: number) => setTimeout(run, ms),
      clearTimeout: (timer?: ReturnType<typeof setTimeout>) => clearTimeout(timer),
    })
    vi.stubGlobal('window', win)
    vi.stubGlobal('document', { getElementById: () => ({ scrollIntoView }) })
    vi.stubGlobal('ResizeObserver', class {
      constructor(run: () => void) {
        resize = () => { if (isWatching) run() }
      }
      observe() { isWatching = true }
      disconnect() { isWatching = false }
    })
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('요약(10초)과 이어 부르는 추이(10초)가 가장 늦게 와도 다시 카드로 내려감', () => {
    stayOnCard({} as HTMLElement, 'record-card')
    resize()
    vi.advanceTimersByTime(20_000)
    resize()
    expect(scrollIntoView).toHaveBeenCalledTimes(2)
  })

  it.each(['wheel', 'touchstart', 'pointerdown', 'keydown'])('사용자가 직접 움직이면(%s) 그 뒤엔 건드리지 않음', (name) => {
    stayOnCard({} as HTMLElement, 'record-card')
    resize()
    win.dispatchEvent(new Event(name))
    resize()
    expect(scrollIntoView).toHaveBeenCalledTimes(1)
  })

  it('화면을 떠나면 멈춤', () => {
    const stop = stayOnCard({} as HTMLElement, 'record-card')
    resize()
    stop()
    resize()
    expect(scrollIntoView).toHaveBeenCalledTimes(1)
  })
})
