// frontend/src/navigation/useStayOnCard.ts
// 주소 끝의 #id로 들어오면 그 카드로 내려가 머무름. 위 카드들이 늦게 떠도 밀려나지 않음 (12/21 QA 31번, 12/23 응원 푸시)
//  - ScrollRestoration은 처음 한 번만 내려가는데, 그때는 화면이 짧거나 카드가 아직 없어서 못 내려감

import { useEffect, type RefObject } from 'react'
import { NavigationType, useLocation, useNavigationType } from 'react-router-dom'
import { TIMEOUT_MS } from '../api/client'

// 위 카드가 가장 늦게 뜨는 때까지 : 요약과, 요약 뒤에 이어 부르는 추이가 각각 응답 제한 시간을 다 쓴 경우 + 그리는 여유 1초 (#684 CodeRabbit)
// 그 전에라도 사용자가 직접 움직이면 바로 멈춤
const STAY_MS = TIMEOUT_MS * 2 + 1000

/** 뒤로 가기는 보던 위치 그대로 둠. 푸시나 주소로 바로 연 화면도 Pop이라 key가 'default'인지로 구분함 */
export function shouldStay(hash: string, cardId: string, type: NavigationType, key: string): boolean {
  return hash === `#${cardId}` && (type !== NavigationType.Pop || key === 'default')
}

/** 카드로 내려가고, 위 카드가 늦게 떠서 밀리면 다시 내려감. 돌려준 함수를 부르면 멈춤 */
export function stayOnCard(page: HTMLElement, cardId: string): () => void {
  let timer: number | undefined
  const observer = new ResizeObserver(() => {
    const card = document.getElementById(cardId)
    if (!card) return // 아직 불러오는 중
    card.scrollIntoView()
    timer ??= window.setTimeout(stop, STAY_MS)
  })
  const events = ['wheel', 'touchstart', 'pointerdown', 'keydown'] as const
  function stop() {
    observer.disconnect() // 사용자가 직접 움직이면 바로 멈춤
    window.clearTimeout(timer)
    events.forEach((name) => window.removeEventListener(name, stop))
  }
  observer.observe(page)
  events.forEach((name) => window.addEventListener(name, stop, { passive: true }))
  return stop
}

export function useStayOnCard(pageRef: RefObject<HTMLElement | null>, cardId: string) {
  const location = useLocation()
  const type = useNavigationType()
  useEffect(() => {
    const page = pageRef.current
    if (!page || !shouldStay(location.hash, cardId, type, location.key)) return
    return stayOnCard(page, cardId)
  }, [pageRef, cardId, location, type]) // location 통째로 : 보고 있던 챌린지로 푸시가 또 와도 다시 내려감
}
