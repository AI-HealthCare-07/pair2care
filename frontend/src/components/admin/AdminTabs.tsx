// frontend/src/components/admin/AdminTabs.tsx
// 백오피스 화면 사이를 오가는 메뉴. 넓은 화면은 한 줄 탭, 폰은 지금 메뉴 이름을 누르면 전체 메뉴가 펼쳐짐
// 이용 현황 상세(/admin/usage)는 대시보드에 딸린 화면이라 대시보드 탭이 켜짐
// 역할이 못 여는 메뉴는 숨김 (막는 건 서버 403). 조회 관리자는 대시보드만, 회원과 관리자, 삭제 요청은 총괄만
import { useId, useState } from 'react'
import { NavLink, useLocation } from 'react-router-dom'
import { useAuth } from '../../auth/useAuth'
import chevronIcon from '../../assets/icon-chevron-down.svg'

const TABS = [
  { to: '/admin', text: '대시보드' },
  { to: '/admin/members', text: '회원 현황', needsSuper: true },
  { to: '/admin/managers', text: '권한 관리', needsSuper: true },
  { to: '/admin/meals', text: '사진 라벨링', needsLabel: true },
  { to: '/admin/foods', text: '새 음식 후보', needsLabel: true },
  { to: '/admin/deletions', text: '삭제 요청', needsSuper: true },
]

export default function AdminTabs() {
  const { state } = useAuth()
  const { pathname } = useLocation()
  const [isOpen, setIsOpen] = useState(false)
  const listId = useId()
  const role = state.status === 'authed' ? state.me.admin_role : null
  const canLabel = role === 'SUPER_ADMIN' || role === 'ADMIN'
  const tabs = TABS.filter((tab) => (canLabel || !tab.needsLabel) && (role === 'SUPER_ADMIN' || !tab.needsSuper))
  const current = TABS.findLast((tab) => pathname.startsWith(tab.to))
  return (
    <nav className="admin-tabs" aria-label="백오피스 화면">
      <button
        type="button"
        className="admin-tabs__toggle"
        aria-expanded={isOpen}
        aria-controls={listId}
        onClick={() => setIsOpen(!isOpen)}
      >
        <span>
          <span className="ui-visually-hidden">전체 메뉴, 지금 화면 </span>
          {current?.text}
        </span>
        <img src={chevronIcon} alt="" />
      </button>
      <div id={listId} className={`admin-tabs__list${isOpen ? ' is-open' : ''}`}>
        {tabs.map((tab) => (
          <NavLink key={tab.to} to={tab.to} end={tab.to === '/admin' && pathname !== '/admin/usage'} className="admin-tabs__link">
            {tab.text}
          </NavLink>
        ))}
      </div>
    </nav>
  )
}
