// frontend/src/components/home/PendingInviteCard.tsx
// 홈 "오늘 할 챌린지" 위의 받은 짝꿍 초대 (12/22). 초대로 가입한 사람이 S-09를 지나치면 초대로 갈 길이 없었음
// 문구는 S-09 맨 아래 카드와 같음. 메일로 받은 초대는 수락하거나 만료될 때까지 남음 (pair/useReceivedInvites.ts)

import { useReceivedInvites } from '../../pair/useReceivedInvites'
import { INVITE_CARD_TEXT, INVITE_CARD_TITLE } from '../../prediction/labels'
import ReceivedInvites from '../pair/ReceivedInvites'

export default function PendingInviteCard() {
  const links = useReceivedInvites()
  if (links.length === 0) return null
  return (
    <section className="home-card" aria-labelledby="home-invite-title">
      <h2 id="home-invite-title" className="home-section-title">
        {INVITE_CARD_TITLE}
      </h2>
      <p className="home-muted">{INVITE_CARD_TEXT}</p>
      <ReceivedInvites links={links} />
    </section>
  )
}
