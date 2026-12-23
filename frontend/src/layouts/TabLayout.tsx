import { useEffect, useState } from 'react'
import { Outlet, useLocation } from 'react-router-dom'
import { isChatEnabled } from '../api/chat'
import ChatButton from '../components/chat/ChatButton'
import BottomNav from '../components/common/BottomNav'
import { navScrollAt, nextNavScroll } from './navScroll'

// 하단 탭 60px. 챗봇 버튼(48px, 탭 위 12px)이 있으면 그 위로 16px 더 비워서 맨 아래 카드가 버튼에 안 가림 (#387 현지 님)
const BOTTOM_SPACE = isChatEnabled ? 60 + 12 + 48 + 16 : 60

export default function TabLayout() {
  const isNavHidden = useNavHidden()
  return (
    <div className={isNavHidden ? 'tab-layout tab-layout--nav-hidden' : 'tab-layout'}>
      {/* border-box: 아래 여백을 100vh 안에 넣음. content-box면 내용이 짧아도 여백만큼 빈 스크롤이 생김 (12/17 멘토 피드백) */}
      <main style={{ boxSizing: 'border-box', maxWidth: 'var(--app-width)', margin: '0 auto', minHeight: '100dvh', paddingBottom: `calc(${BOTTOM_SPACE}px + env(safe-area-inset-bottom))` }}>
        <Outlet />   {/* 지금 주소에 맞는 자식 페이지가 여기에 그려짐 */}
      </main>
      <ChatButton />
      <BottomNav />
    </div>
  )
}

/** 내리는 동안 true. 다른 화면으로 가면 다시 보임 */
function useNavHidden(): boolean {
  const { pathname } = useLocation()
  const [hiddenOn, setHiddenOn] = useState<string | null>(null) // 메뉴를 숨긴 화면 주소
  useEffect(() => {
    let state = navScrollAt(window.scrollY)
    const onScroll = () => {
      state = nextNavScroll(state, window.scrollY, document.documentElement.scrollHeight - window.innerHeight)
      setHiddenOn(state.hidden ? pathname : null)
    }
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => {
      window.removeEventListener('scroll', onScroll)
      setHiddenOn(null) // 스크롤 없이 되돌아와도 숨은 채로 열리지 않게 (#610 현지 님)
    }
  }, [pathname])
  return hiddenOn === pathname
}
