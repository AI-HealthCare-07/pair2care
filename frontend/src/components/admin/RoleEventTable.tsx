// 관리자 역할 변경 이력 (api.md 14-12). 번호만 보여 주고 이름과 이메일은 넣지 않음
import { useCallback, useState } from 'react'
import { adminApi } from '../../api/adminApi'
import ListStatus from './ListStatus'
import { dateTimeText, REASON_TEXT, roleName } from './adminMember'
import { usePagedList } from './usePagedList'

export default function RoleEventTable() {
  const [attempt, setAttempt] = useState({})
  // eslint-disable-next-line react-hooks/exhaustive-deps -- attempt가 바뀌면 첫 쪽부터 다시 받음
  const load = useCallback((cursor: number | null) => adminApi.listRoleEvents(cursor), [attempt])
  const list = usePagedList(load, '변경 이력을 불러오지 못했어요.')
  return (
    <>
      {list.items.length > 0 && (
        <table className="admin-table">
          <caption className="ui-visually-hidden">관리자 역할 변경 이력, 최근 순</caption>
          <thead>
            <tr>
              <th scope="col">대상</th>
              <th scope="col">처리 시각</th>
              <th scope="col">처리한 사람</th>
              <th scope="col">이전 역할</th>
              <th scope="col">새 역할</th>
              <th scope="col">이유</th>
            </tr>
          </thead>
          <tbody>
            {list.items.map((event) => (
              <tr key={event.id}>
                <td className="admin-table__name">{event.target_id}번 회원</td>
                <td data-label="처리 시각">{dateTimeText(event.changed_at)}</td>
                <td data-label="처리한 사람">{event.actor_id}번</td>
                <td data-label="이전 역할">{roleName(event.old_role)}</td>
                <td data-label="새 역할">{roleName(event.new_role)}</td>
                <td data-label="이유">{REASON_TEXT[event.reason_code]}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {!list.isLoading && !list.error && list.items.length === 0 && (
        <p className="meal-status">아직 변경 이력이 없어요.</p>
      )}
      <ListStatus {...list} onMore={() => void list.loadMore()} onRetry={() => setAttempt({})} />
    </>
  )
}
