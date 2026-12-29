// frontend/src/components/common/CrisisNoticeCard.tsx
// 109 안내 카드 (REQ-NFR-015), 챗봇 응급 증상 119 안내도 같은 카드. 막는 느낌 없이 부드럽게, 전화번호는 눌러서 바로 걸 수 있게
// 문구는 서버가 준 그대로 ("피곤해 죽겠다" 같은 일상 표현에도 걸릴 수 있어서 "혹시"로 시작)
import { useId } from 'react'
import type { CrisisNotice } from '../../api/crisisNotice'
import './crisis.css'

export default function CrisisNoticeCard({ notice }: { notice: CrisisNotice }) {
  const titleId = useId() // 챗봇처럼 한 화면에 카드가 여럿이어도 제목 id가 겹치지 않게 (#373 현지 리뷰)
  const [main, ...rest] = notice.message.split('\n\n') // 전화할 이유 바로 아래에 버튼, 나머지 안내는 그 뒤 (109는 한 문단)
  return (
    <aside className="crisis-card" aria-labelledby={titleId}>
      <p className="crisis-card__title" id={titleId}>
        {notice.title}
      </p>
      <p className="crisis-card__message">{main}</p>
      <a className="ui-btn ui-btn--secondary crisis-card__call" href={`tel:${notice.phone}`}>
        {notice.phone}에 전화하기
      </a>
      {rest.map((text) => (
        <p key={text} className="crisis-card__message">
          {text}
        </p>
      ))}
    </aside>
  )
}
