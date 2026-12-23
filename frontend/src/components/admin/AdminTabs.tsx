// frontend/src/components/admin/AdminTabs.tsx
// 백오피스 화면(요약, 사진 라벨링, 새 음식 후보, 삭제 요청) 사이를 오가는 링크
// 조회 관리자는 사진 화면이 403이라 요약만 보임 (AdminHomePage canLabel과 같은 조건). 삭제 요청은 총괄만
import { NavLink } from 'react-router-dom'
import { useAuth } from '../../auth/useAuth'

const TABS = [
  { to: '/admin', text: '요약' },
  { to: '/admin/meals', text: '사진 라벨링', needsLabel: true },
  { to: '/admin/foods', text: '새 음식 후보', needsLabel: true },
  { to: '/admin/deletions', text: '삭제 요청', needsSuper: true },
]

export default function AdminTabs() {
  const { state } = useAuth()
  const role = state.status === 'authed' ? state.me.admin_role : null
  const canLabel = role === 'SUPER_ADMIN' || role === 'ADMIN'
  return (
    <nav className="admin-tabs" aria-label="백오피스 화면">
      {TABS.filter((tab) => (canLabel || !tab.needsLabel) && (role === 'SUPER_ADMIN' || !tab.needsSuper)).map((tab) => (
        <NavLink key={tab.to} to={tab.to} end className="admin-tabs__link">
          {tab.text}
        </NavLink>
      ))}
    </nav>
  )
}
