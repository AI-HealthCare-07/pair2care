// frontend/src/components/pair/ReceivedInvites.tsx
// 받은 초대 버튼 묶음. 홈 카드와 S-09 카드가 같이 씀 (누가 보냈는지 알면 닉네임을 넣음)
import { Link } from 'react-router-dom'
import type { InviteLink } from '../../pair/useReceivedInvites'
import { INVITE_CARD_BUTTON } from '../../prediction/labels'
import './pair.css'

export default function ReceivedInvites({ links }: { links: InviteLink[] }) {
  return (
    <div className="pair-received">
      {links.map(({ to, nickname }) => (
        <Link key={to} className="ui-btn ui-btn--accent ui-btn--full" to={to}>
          {nickname ? `${nickname}님 ${INVITE_CARD_BUTTON}` : INVITE_CARD_BUTTON}
        </Link>
      ))}
    </div>
  )
}
