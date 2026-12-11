// frontend/src/components/record/FocusCard.tsx
// 기록 탭 맨 위 "나에게 맞춘 카드" (S-18 고혈압·당뇨에 따라 먼저 보여 줄 카드, 멘토링 제안 사용자별 대시보드)
//  - 내용은 순수 함수 buildFocusCard (records/focusCard.ts, 테스트 있음). 여기선 그리기만
//  - 요약을 불러오는 중이거나 못 불러왔거나, 보여 줄 질환이 없으면 숨김

import { Link } from 'react-router-dom'
import type { DashboardSummary } from '../../api/dashboard'
import { buildFocusCard } from '../../records/focusCard'
import './record.css'

export default function FocusCard({ summary }: { summary: DashboardSummary | null }) {
  const card = summary ? buildFocusCard(summary) : null
  if (!card) return null

  const lines = card.kind === 'ACTIVITY' ? card.lines : [card.record.text, ...(card.meal ? [card.meal] : [])]
  const link = card.kind === 'ACTIVITY' ? card.link : card.record
  return (
    <section className="record-card focus-card" aria-labelledby="focus-card-title">
      <div className="record-card__head">
        <h2 id="focus-card-title" className="record-card__title">
          {card.title}
        </h2>
        {card.kind !== 'ACTIVITY' && <span className="record-muted">이번 주</span>}
      </div>
      {card.kind !== 'ACTIVITY' && <p className="record-muted focus-card__message">{card.message}</p>}
      {card.kind === 'MANAGED' && card.extra && <p className="focus-card__extra">{card.extra}</p>}
      <ul className="focus-card__lines">
        {lines.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
      <Link className="focus-card__link" to={link.to}>
        {link.label} →
      </Link>
      {card.notice && <p className="record-muted focus-card__notice">{card.notice}</p>}
    </section>
  )
}
