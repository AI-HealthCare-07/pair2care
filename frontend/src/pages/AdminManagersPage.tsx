// frontend/src/pages/AdminManagersPage.tsx
// 백오피스 권한 관리 (/admin/managers, api.md 14-10 ~ 14-13). 총괄만. 목록, 지정과 변경과 회수, 변경 이력, 접속기록
// 총괄 역할은 여기서 못 바꿈 (operations.md 2장)
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import type { AssignableRole, Manager } from '../api/admin'
import type { AdminRole } from '../api/users'
import { adminApi } from '../api/adminApi'
import { useAuth } from '../auth/useAuth'
import Button from '../components/common/Button'
import Chip from '../components/common/Chip'
import Select from '../components/common/Select'
import TopBar from '../components/common/TopBar'
import AccessLogTable from '../components/admin/AccessLogTable'
import AdminTabs from '../components/admin/AdminTabs'
import ListStatus from '../components/admin/ListStatus'
import RoleDialog, { type RoleDialogMode, type RoleTarget } from '../components/admin/RoleDialog'
import RoleEventTable from '../components/admin/RoleEventTable'
import { dateText, ROLE_TEXT, roleName } from '../components/admin/adminMember'
import { usePagedList } from '../components/admin/usePagedList'
import '../components/meal/meal.css'
import '../components/admin/admin.css'

const ROLES: AdminRole[] = ['SUPER_ADMIN', 'ADMIN', 'VIEWER']

const VIEWS = { managers: '관리자 목록', events: '변경 이력', access: '접속기록' }

const targetOf = (manager: Manager): RoleTarget => ({
  id: manager.id,
  nickname: manager.nickname,
  email: manager.email,
  role: manager.admin_role,
  version: manager.role_version,
  deletionId: manager.deletion_request_id,
})

export default function AdminManagersPage() {
  const navigate = useNavigate()
  const { state } = useAuth()
  const myId = state.status === 'authed' ? state.me.id : null
  // 대시보드에서 고른 역할, 회원 상세에서 지정하려는 회원
  const passed = useLocation().state as { role?: AdminRole; assignId?: number } | null
  const [filter, setFilter] = useState<{ role: AdminRole | null }>({ role: passed?.role ?? null })
  const [view, setView] = useState<keyof typeof VIEWS>('managers')
  const [dialog, setDialog] = useState<RoleDialogMode | null>(
    passed?.assignId ? { kind: 'assign', memberId: passed.assignId } : null,
  )
  const [done, setDone] = useState<{ text: string; deletionId: number | null } | null>(null)
  const doneRef = useRef<HTMLDivElement>(null)
  const load = useCallback((cursor: number | null) => adminApi.listManagers(filter.role, cursor), [filter])
  const list = usePagedList(load, '관리자를 불러오지 못했어요.')
  const counts = list.page?.manager_counts
  const total = counts && counts.SUPER_ADMIN + counts.ADMIN + counts.VIEWER

  // 회수하면 누른 버튼이 사라져서 결과 안내로 초점을 옮김
  useEffect(() => {
    if (done) doneRef.current?.focus()
  }, [done])

  const reload = useCallback(() => setFilter((prev) => ({ ...prev })), [])

  function closeDialog() {
    setDialog(null)
    if (passed?.assignId) navigate('.', { replace: true, state: null }) // 새로고침해도 창이 다시 안 뜨게
  }

  function finish(target: RoleTarget, newRole: AssignableRole | null) {
    closeDialog()
    reload()
    setDone({
      text: newRole
        ? `${target.id}번 회원을 ${roleName(newRole)}로 바꿨어요.`
        : `${target.id}번 회원의 관리자 권한을 회수했어요.`,
      deletionId: newRole ? null : target.deletionId,
    })
  }

  function open(mode: RoleDialogMode) {
    setDone(null)
    setDialog(mode)
  }

  return (
    <div className="meal-screen admin-screen">
      <TopBar title="백오피스" onBack={() => navigate('/home')} />
      <main className="meal-page admin-page">
        <AdminTabs />
        <div className="admin-managers__head">
          <div className="admin-segment" role="radiogroup" aria-label="보기">
            {(Object.keys(VIEWS) as (keyof typeof VIEWS)[]).map((key) => (
              <Chip key={key} mode="radio" selected={view === key} onClick={() => setView(key)}>
                {VIEWS[key]}
              </Chip>
            ))}
          </div>
          {view === 'managers' && (
            <div className="admin-managers__tools">
              <Select
                aria-label="역할 거르기"
                placeholder="역할"
                options={[null, ...ROLES].map((role) => ({
                  value: role ?? '',
                  label: `${role ? ROLE_TEXT[role] : '전체'}${counts ? ` ${role ? counts[role] : total}명` : ''}`,
                }))}
                value={filter.role ?? ''}
                onChange={(role) => setFilter({ role: (role || null) as AdminRole | null })}
              />
              <Button onClick={() => open({ kind: 'assign' })}>관리자 지정</Button>
            </div>
          )}
        </div>
        {done && (
          <div ref={doneRef} className="admin-done" role="status" tabIndex={-1}>
            {done.text}
            {done.deletionId !== null && (
              <Link to={`/admin/deletions#deletion-${done.deletionId}`}>삭제 요청 보기</Link>
            )}
          </div>
        )}
        {view === 'events' && <RoleEventTable key={done?.text} />}
        {view === 'access' && <AccessLogTable />}
        {view === 'managers' && (
          <>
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
                    <th scope="col">회원 번호</th>
                    <th scope="col">닉네임</th>
                    <th scope="col">이메일</th>
                    <th scope="col">마지막 로그인</th>
                    <th scope="col">역할 지정일</th>
                    <th scope="col">역할</th>
                    <th scope="col">
                      <span className="ui-visually-hidden">권한 바꾸기</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {list.items.map((manager) => (
                    <tr key={manager.id}>
                      <td data-label="회원 번호">{manager.id}</td>
                      <td className="admin-table__name">
                        {manager.nickname}
                        {manager.id === myId && ' (본인)'}
                      </td>
                      <td data-label="이메일">{manager.email}</td>
                      <td data-label="마지막 로그인">{dateText(manager.last_login)}</td>
                      <td data-label="역할 지정일">{dateText(manager.role_assigned_at)}</td>
                      <td className="admin-table__status">
                        <span className="admin-badge">{ROLE_TEXT[manager.admin_role]}</span>
                        {manager.deletion_request_id !== null && (
                          <span className="admin-badge admin-badge--warn">삭제 요청</span>
                        )}
                      </td>
                      <td className="admin-table__action">
                        {manager.admin_role !== 'SUPER_ADMIN' && (
                          <div className="admin-table__buttons">
                            {/* 삭제를 접수한 관리자는 회수만 (서버도 409) */}
                            {manager.deletion_request_id === null && (
                              <button
                                type="button"
                                className="admin-table__open"
                                aria-label={`${manager.id}번 관리자 역할 변경`}
                                onClick={() => open({ kind: 'change', target: targetOf(manager) })}
                              >
                                변경
                              </button>
                            )}
                            <button
                              type="button"
                              className="admin-table__open"
                              aria-label={`${manager.id}번 관리자 권한 회수`}
                              onClick={() => open({ kind: 'revoke', target: targetOf(manager) })}
                            >
                              회수
                            </button>
                          </div>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {!list.isLoading && !list.error && list.items.length === 0 && (
              <p className="meal-status">이 역할의 관리자가 없어요.</p>
            )}
            <ListStatus {...list} onMore={() => void list.loadMore()} onRetry={reload} />
          </>
        )}
        {dialog && <RoleDialog mode={dialog} onClose={closeDialog} onDone={finish} onStale={reload} />}
      </main>
    </div>
  )
}
