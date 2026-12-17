// frontend/src/components/admin/AdminTabs.tsx
// 백오피스 화면(요약, 사진 라벨링, 새 음식 후보) 사이를 오가는 링크
import { NavLink } from 'react-router-dom'

const TABS = [
  { to: '/admin', text: '요약' },
  { to: '/admin/meals', text: '사진 라벨링' },
  { to: '/admin/foods', text: '새 음식 후보' },
]

export default function AdminTabs() {
  return (
    <nav className="admin-tabs" aria-label="백오피스 화면">
      {TABS.map((tab) => (
        <NavLink key={tab.to} to={tab.to} end className="admin-tabs__link">
          {tab.text}
        </NavLink>
      ))}
    </nav>
  )
}
