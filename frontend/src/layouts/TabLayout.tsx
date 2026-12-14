import { Outlet } from 'react-router-dom'
import { isChatEnabled } from '../api/chat'
import ChatButton from '../components/chat/ChatButton'
import BottomNav from '../components/common/BottomNav'

// 하단 탭 76px. 챗봇 버튼(56px, 탭 위 16px)이 있으면 그 위로 16px 더 비워서 맨 아래 카드가 버튼에 안 가림 (#387 현지 님)
const BOTTOM_SPACE = isChatEnabled ? 76 + 16 + 56 + 16 : 76

export default function TabLayout() {
  return (
    <div>
      <main style={{ maxWidth: 375, margin: '0 auto', minHeight: '100vh', paddingBottom: `calc(${BOTTOM_SPACE}px + env(safe-area-inset-bottom))` }}>
        <Outlet />   {/* 지금 주소에 맞는 자식 페이지가 여기에 그려짐 */}
      </main>
      <ChatButton />
      <BottomNav />
    </div>
  )
}