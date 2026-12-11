// frontend/src/components/chat/ChatButton.tsx
// 탭 화면 오른쪽 아래에 떠 있는 챗봇 버튼 (12/11 지연). 누르면 /chat (하단 탭 없는 새 화면)
//  - 하단 탭이 있는 모든 화면에서 보임 (TabLayout에 붙음, 12/11 지연: 어떤 메뉴에서든)
import { Link } from 'react-router-dom'
import { isChatEnabled } from '../../api/chat'
import './chat.css'

export default function ChatButton() {
  if (!isChatEnabled) return null
  return (
    <Link className="chat-fab" to="/chat" aria-label="건강 도우미에게 물어보기">
      <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z" />
        <path d="M8.5 11.5h.01M12 11.5h.01M15.5 11.5h.01" />
      </svg>
    </Link>
  )
}
