import { useEffect, useState, type CSSProperties } from 'react'
import { Outlet, useLocation } from 'react-router-dom'
import { isChatEnabled } from '../api/chat'
import ChatButton from '../components/chat/ChatButton'
import BottomNav from '../components/common/BottomNav'
import { navScrollAt, nextNavScroll } from './navScroll'
import { isTwoColumn } from './twoColumn'
import './TabLayout.css'

const NAV_HEIGHT = 60
// 챗봇 버튼(높이 67px, 탭 위 10px)이 맨 아래 카드의 버튼을 가리지 않게 그 위로 16px 더 비움 (#387, #700 현지 님)
const CHAT_SPACE = 10 + 67 + 16
// 맨 아래가 안내 글이거나 왼쪽 링크라 챗봇 버튼과 겹쳐도 되는 화면은 비우지 않음 (12/24 지연). 맨 아래 오른쪽에 누를 것을 두면 여기서 빼기
const isChatOverlapOk = (pathname: string) => /^\/(home|my|records)(\/|$)/.test(pathname)

export default function TabLayout() {
  const isNavHidden = useNavHidden()
  const { pathname } = useLocation()
  const bottomSpace = NAV_HEIGHT + (isChatEnabled && !isChatOverlapOk(pathname) ? CHAT_SPACE : 0)
  const className = ['tab-layout', isTwoColumn(pathname) && 'tab-layout--wide', isNavHidden && 'tab-layout--nav-hidden'].filter(Boolean).join(' ')
  return (
    <div className={className} style={{ '--phone-tab-bottom': `${bottomSpace}px` } as CSSProperties}>
      <main className="tab-layout__main">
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
