// frontend/src/components/chat/ChatButton.tsx
// 탭 화면 오른쪽 아래에 떠 있는 챗봇 버튼 (12/11 지연), 토닥 얼굴 (12/24). 누르면 /chat (하단 탭 없는 새 화면)
//  - 하단 탭이 있는 모든 화면에서 보임 (TabLayout에 붙음, 12/11 지연: 어떤 메뉴에서든)
import { Link } from 'react-router-dom'
import { isChatEnabled } from '../../api/chat'
import './chat.css'

export default function ChatButton() {
  if (!isChatEnabled) return null
  return (
    <Link className="chat-fab" to="/chat" aria-label="토닥에게 물어보기">
      <img src="/todak-icon.svg" alt="" width="48" height="48" />
      <span className="chat-fab__label">토닥에게 물어보기</span>
    </Link>
  )
}
