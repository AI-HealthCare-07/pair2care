// frontend/src/challenges/seoulToday.ts
// 챌린지 화면의 "오늘"(KST)을 한곳에서 관리 (지희 #353 제안, 12/11)
//  - 체크 버튼을 눌러야만 날짜가 바뀌던 것을 : KST 자정, 화면 복귀(다른 앱, 다른 탭에서 돌아옴), 체크와 취소 응답 때 다시 확인
//  - 날짜만 바꾸고, 새 주가 되면 다시 불러오는 건 쓰는 쪽이 weekStartOf(today)에 걸어서 (서버 요청을 줄임)
//  - 화면을 떠나면 타이머와 이벤트를 정리
import { useCallback, useEffect, useState } from 'react'
import { dateInSeoul } from '../api/challenges'

const DAY_MS = 86_400_000
const KST_OFFSET_MS = 9 * 3_600_000

/** 지금부터 다음 KST 자정까지 남은 ms */
export function msUntilNextSeoulDay(now = Date.now()): number {
  return DAY_MS - ((now + KST_OFFSET_MS) % DAY_MS)
}

/** [오늘(KST, YYYY-MM-DD), 지금 날짜로 다시 맞추기] */
export function useSeoulToday(): [string, () => void] {
  const [today, setToday] = useState(dateInSeoul)
  const refresh = useCallback(() => setToday(dateInSeoul()), []) // 같은 날이면 그대로라 다시 그리지 않음

  useEffect(() => {
    let timer = 0
    // 자정 1초 뒤에 맞춤. 잠자기나 백그라운드로 늦게 불려도 refresh가 지금 날짜를 다시 읽어서 괜찮음
    const schedule = () => {
      timer = window.setTimeout(() => {
        refresh()
        schedule()
      }, msUntilNextSeoulDay() + 1000)
    }
    schedule()
    const onVisible = () => {
      if (document.visibilityState === 'visible') refresh()
    }
    document.addEventListener('visibilitychange', onVisible)
    window.addEventListener('focus', refresh)
    return () => {
      window.clearTimeout(timer)
      document.removeEventListener('visibilitychange', onVisible)
      window.removeEventListener('focus', refresh)
    }
  }, [refresh])

  return [today, refresh]
}
