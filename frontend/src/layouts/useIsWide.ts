import { useSyncExternalStore } from 'react'

// 태블릿부터. CSS의 @media (min-width: 768px)와 같은 값 (TabLayout.css, BottomNav.css, home.css, chat.css)
const WIDE = '(min-width: 768px)'

function subscribe(onChange: () => void) {
  const query = window.matchMedia(WIDE)
  query.addEventListener('change', onChange)
  return () => query.removeEventListener('change', onChange)
}

/** 카드를 두 줄로 놓을 만큼 넓은 창인지. 창을 줄이거나 태블릿을 돌리면 바로 바뀜 */
export function useIsWide(): boolean {
  return useSyncExternalStore(subscribe, () => window.matchMedia(WIDE).matches, () => false)
}
