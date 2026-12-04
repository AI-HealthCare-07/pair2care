// frontend/src/components/common/ComingSoon.tsx
// 아직 만들지 않은 탭에 띄우는 "서비스 준비 중" 안내 (12/3, 짝꿍 API 8-2~8-6 전까지). 빈 제목만 보이지 않게
import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import './common.css'

interface Props {
  title: string
  icon: ReactNode
  children: ReactNode
}

export default function ComingSoon({ title, icon, children }: Props) {
  return (
    <section className="coming-soon" aria-labelledby="coming-soon-title">
      <h1 className="coming-soon__page-title">{title}</h1>
      <div className="coming-soon__body">
        <span className="coming-soon__badge" aria-hidden="true">
          {icon}
        </span>
        <p id="coming-soon-title" className="coming-soon__headline">
          서비스 준비 중이에요
        </p>
        <p className="coming-soon__text">{children}</p>
        <Link className="ui-btn ui-btn--secondary" to="/home">
          홈으로 가기
        </Link>
      </div>
    </section>
  )
}
