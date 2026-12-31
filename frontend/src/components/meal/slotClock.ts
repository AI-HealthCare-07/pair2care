// frontend/src/components/meal/slotClock.ts
// 음식 고르기(S-22)에서 아직 안 온 끼니를 막는 기준 시각. 화면을 열어 둔 채 11시, 16시, 자정이 지나도 끼니가 열리게 함

import { useEffect, useState } from 'react'

const HOUR_MS = 3_600_000
const DAY_MS = 24 * HOUR_MS
const KST_OFFSET_MS = 9 * HOUR_MS
/** 점심, 저녁, 다음 날이 시작하는 시 (mealSlots의 slotOf 경계와 같음) */
const NEXT_SLOT_HOURS = [11, 16, 24]

/** 지금부터 다음 끼니가 시작할 때까지 남은 ms */
export function msUntilNextSlot(now: Date): number {
  const elapsed = (now.getTime() + KST_OFFSET_MS) % DAY_MS
  const next = NEXT_SLOT_HOURS.map((hour) => hour * HOUR_MS).find((start) => start > elapsed) ?? DAY_MS
  return next - elapsed
}

/** 끼니가 넘어가거나 화면으로 돌아오면(백그라운드에서는 타이머가 멈출 수 있음) 지금 시각을 알림. 돌려준 함수로 정리 */
export function watchSlotClock(onChange: (now: Date) => void): () => void {
  let timer = 0
  const schedule = () => {
    // 끼니가 시작하고 1초 뒤에 맞춤
    timer = window.setTimeout(() => {
      onChange(new Date())
      schedule()
    }, msUntilNextSlot(new Date()) + 1000)
  }
  schedule()
  const onVisible = () => {
    if (document.visibilityState !== 'visible') return
    onChange(new Date())
    window.clearTimeout(timer) // 멈춰 있던 만큼 늦어진 타이머를 다시 맞춤
    schedule()
  }
  document.addEventListener('visibilitychange', onVisible)
  return () => {
    window.clearTimeout(timer)
    document.removeEventListener('visibilitychange', onVisible)
  }
}

export function useSlotClock(): Date {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => watchSlotClock(setNow), [])
  return now
}
