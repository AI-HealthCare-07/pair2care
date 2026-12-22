// frontend/src/pages/AdminManagersPage.tsx
// 백오피스 관리자 현황 (/admin/managers, api.md 14-10). 총괄만, 조회만. 역할 지정은 아직 운영 DB에서 함 (operations.md 2장)
import { useCallback, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import type { AdminRole } from '../api/users'
import { adminApi } from '../api/adminApi'
import { useAuth } from '../auth/useAuth'
import Chip from '../components/common/Chip'
import TopBar from '../components/common/TopBar'
import AdminTabs from '../components/admin/AdminTabs'
import ListStatus from '../components/admin/ListStatus'
import { dateText, ROLE_TEXT } from '../components/admin/adminMember'
import { usePagedList } from '../components/admin/usePagedList'
import '../components/meal/meal.css'
import '../components/admin/admin.css'

const ROLES: AdminRole[] = ['SUPER_ADMIN', 'ADMIN', 'VIEWER']

export default function AdminManagersPage() {
  const navigate = useNavigate()
  const { state } = useAuth()
  const myId = state.status === 'authed' ? state.me.id : null
  const passed = (useLocation().state as { role?: AdminRole } | null)?.role ?? null // 대시보드에서 고른 역할
  const [filter, setFilter] = useState<{ role: AdminRole | null }>({ role: passed })
  const load = useCallback((cursor: number | null) => adminApi.listManagers(filter.role, cursor), [filter])
  const list = usePagedList(load, '관리자를 불러오지 못했어요.')
  const counts = list.page?.manager_counts
  const total = counts && counts.SUPER_ADMIN + counts.ADMIN + counts.VIEWER

  return (
    <div className="meal-screen admin-screen">
      <TopBar title="관리자 관리" onBack={() => navigate('/my')} />
      <main className="meal-page admin-page">
        <AdminTabs />
        <div className="admin-page__filters" role="radiogroup" aria-label="역할 거르기">
          {[null, ...ROLES].map((role) => (
            <Chip
              key={role ?? 'all'}
              mode="radio"
              className="admin-chip"
              selected={filter.role === role}
              onClick={() => setFilter({ role })}
            >
              {role ? ROLE_TEXT[role] : '전체'}
              {counts && ` ${role ? counts[role] : total}명`}
            </Chip>
          ))}
        </div>
        {counts && counts.SUPER_ADMIN !== 1 && (
          <p className="admin-check" role="status">
            총괄이 {counts.SUPER_ADMIN}명이에요. 한 명이어야 해서 확인이 필요해요.
          </p>
        )}
        {list.page && list.page.inactive_manager_count > 0 && (
          <p className="admin-check" role="status">
            막힌 계정 {list.page.inactive_manager_count}개에 관리자 역할이 남아 있어요. 확인이 필요해요.
          </p>
        )}
        {list.items.length > 0 && (
          <table className="admin-table">
            <caption className="ui-visually-hidden">관리자 목록</caption>
            <thead>
              <tr>
                <th scope="col">번호</th>
                <th scope="col">닉네임</th>
                <th scope="col">이메일</th>
                <th scope="col">마지막 로그인</th>
                <th scope="col">역할 지정일</th>
                <th scope="col">역할</th>
              </tr>
            </thead>
            <tbody>
              {list.items.map((manager) => (
                <tr key={manager.id}>
                  <td data-label="번호">{manager.id}</td>
                  <td className="admin-table__name">
                    {manager.nickname}
                    {manager.id === myId && ' (본인)'}
                  </td>
                  <td data-label="이메일">{manager.email}</td>
                  <td data-label="마지막 로그인">{dateText(manager.last_login)}</td>
                  <td data-label="역할 지정일">{dateText(manager.role_assigned_at)}</td>
                  <td className="admin-table__status">
                    <span className="admin-badge">{ROLE_TEXT[manager.admin_role]}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {!list.isLoading && !list.error && list.items.length === 0 && (
          <p className="meal-status">이 역할의 관리자가 없어요.</p>
        )}
        <ListStatus {...list} onMore={() => void list.loadMore()} onRetry={() => setFilter({ ...filter })} />
      </main>
    </div>
  )
}
