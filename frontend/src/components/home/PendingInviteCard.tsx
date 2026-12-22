// frontend/src/components/home/PendingInviteCard.tsx
// 홈 "오늘 할 챌린지" 위의 받은 짝꿍 초대 (12/22). 초대로 가입한 사람이 S-09를 지나치면 초대로 갈 길이 없었음
// 문구와 사라지는 때는 S-09 맨 아래 카드와 같음 : 초대 화면을 열거나 탭을 닫으면 없어짐 (auth/pendingInvite.ts)

import { useState } from 'react'
import { Link } from 'react-router-dom'
import { isPairEnabled } from '../../api/pairs'
import { readPendingInvite } from '../../auth/pendingInvite'
import { INVITE_CARD_BUTTON, INVITE_CARD_TEXT, INVITE_CARD_TITLE } from '../../prediction/labels'

export default function PendingInviteCard() {
  const [invitePath] = useState(() => (isPairEnabled ? readPendingInvite() : null))
  if (!invitePath) return null
  return (
    <section className="home-card" aria-labelledby="home-invite-title">
      <h2 id="home-invite-title" className="home-section-title">
        {INVITE_CARD_TITLE}
      </h2>
      <p className="home-muted">{INVITE_CARD_TEXT}</p>
      <Link className="ui-btn ui-btn--accent" to={invitePath}>
        {INVITE_CARD_BUTTON}
      </Link>
    </section>
  )
}
