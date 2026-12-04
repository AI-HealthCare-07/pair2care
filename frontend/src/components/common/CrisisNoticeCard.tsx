// frontend/src/components/common/CrisisNoticeCard.tsx
// 109 안내 카드 (REQ-NFR-015). 막는 느낌 없이 부드럽게, 전화번호는 눌러서 바로 걸 수 있게
// 문구는 서버가 준 그대로 ("피곤해 죽겠다" 같은 일상 표현에도 걸릴 수 있어서 "혹시"로 시작)
import type { CrisisNotice } from '../../api/crisisNotice'
import './crisis.css'

export default function CrisisNoticeCard({ notice }: { notice: CrisisNotice }) {
  return (
    <aside className="crisis-card" aria-labelledby="crisis-card-title">
      <p className="crisis-card__title" id="crisis-card-title">
        {notice.title}
      </p>
      <p className="crisis-card__message">{notice.message}</p>
      <a className="ui-btn ui-btn--secondary crisis-card__call" href={`tel:${notice.phone}`}>
        {notice.phone}에 전화하기
      </a>
    </aside>
  )
}
