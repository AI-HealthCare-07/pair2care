// frontend/src/layouts/navScroll.ts
// 내릴 때 하단 메뉴 숨기기 (12/23, 6주차 멘토링 "폰에서는 아래가 무거워 보임")

export interface NavScroll {
  hidden: boolean
  y: number // 바로 앞 스크롤 위치
  anchor: number // 방향을 바꾼 곳. 여기서 얼마나 움직였는지로 숨기고 보임
}

const EDGE = 60 // 맨 위, 맨 끝에서 이만큼까지는 늘 보임 (메뉴 높이)
const HIDE_AFTER = 24 // 손이 살짝 흔들린 정도로는 안 숨김
const SHOW_AFTER = 8 // 조금만 올려도 바로 보임
const JUMP = 200 // 한 번에 이보다 많이 내려가면 손이 아니라 화면이 옮긴 것 (뒤로 가기, 기록 카드로 바로 가기)

export const navScrollAt = (y: number): NavScroll => ({ hidden: false, y, anchor: y })

/** maxY : 끝까지 내렸을 때의 위치. 아이폰은 끝에서 튕겨 0보다 작거나 maxY보다 클 수 있음 */
export function nextNavScroll(prev: NavScroll, y: number, maxY: number): NavScroll {
  if (y <= EDGE || y >= maxY - EDGE) return navScrollAt(y)
  if (prev.hidden) {
    const anchor = Math.max(prev.anchor, y)
    return anchor - y >= SHOW_AFTER ? navScrollAt(y) : { hidden: true, y, anchor }
  }
  if (y - prev.y > JUMP) return navScrollAt(y)
  const anchor = Math.min(prev.anchor, y)
  return y - anchor >= HIDE_AFTER ? { hidden: true, y, anchor: y } : { hidden: false, y, anchor }
}
