// 운영진 접속기록 (api.md 14-13). 번호만 보여 주고 이름과 이메일은 넣지 않음
import { useCallback, useState, type FormEvent } from 'react'
import type { AccessLogQuery } from '../../api/admin'
import { adminApi } from '../../api/adminApi'
import Button from '../common/Button'
import Input from '../common/Input'
import ListStatus from './ListStatus'
import { ACTION_TEXT, EMPTY_LOG_FORM, resultOf, toLogQuery, type AccessLogForm } from './accessLog'
import { dateTimeText } from './adminMember'
import { usePagedList } from './usePagedList'

export default function AccessLogTable() {
  const [form, setForm] = useState(EMPTY_LOG_FORM)
  const [problem, setProblem] = useState<{ problem: string; field: 'userId' | 'date' } | null>(null)
  const [query, setQuery] = useState<AccessLogQuery>({})
  const load = useCallback((cursor: number | null) => adminApi.listAccessLogs(query, cursor), [query])
  const list = usePagedList(load, '접속기록을 불러오지 못했어요.')

  function change(values: Partial<AccessLogForm>) {
    setForm((prev) => ({ ...prev, ...values }))
    setProblem(null)
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    const result = toLogQuery(form)
    if ('problem' in result) setProblem(result)
    else setQuery(result.query)
  }

  function reset() {
    setForm(EMPTY_LOG_FORM)
    setProblem(null)
    setQuery({})
  }

  return (
    <>
      <form className="admin-card admin-filter" onSubmit={submit} noValidate>
        <Input
          label="요청한 회원 번호"
          value={form.userId}
          inputMode="numeric"
          autoComplete="off"
          placeholder="예: 41"
          error={problem?.field === 'userId' ? problem.problem : undefined}
          onChange={(e) => change({ userId: e.target.value })}
        />
        <div className="admin-filter__dates">
          <Input
            label="시작 날짜"
            type="date"
            value={form.from}
            error={problem?.field === 'date' ? problem.problem : undefined}
            onChange={(e) => change({ from: e.target.value })}
          />
          <Input label="끝 날짜" type="date" value={form.to} onChange={(e) => change({ to: e.target.value })} />
        </div>
        <div className="admin-filter__actions">
          <Button variant="secondary" onClick={reset} type="button">
            초기화
          </Button>
          <Button type="submit">검색</Button>
        </div>
      </form>
      {list.items.length > 0 && (
        <table className="admin-table">
          <caption className="ui-visually-hidden">운영진 접속기록, 최근 순</caption>
          <thead>
            <tr>
              <th scope="col">한 일</th>
              <th scope="col">시각</th>
              <th scope="col">요청한 회원 번호</th>
              <th scope="col">대상 회원 번호</th>
              <th scope="col">접속 IP</th>
              <th scope="col">결과</th>
            </tr>
          </thead>
          <tbody>
            {list.items.map((log) => {
              const result = resultOf(log.status_code)
              return (
                <tr key={log.id}>
                  <td className="admin-table__name">{ACTION_TEXT[log.action]}</td>
                  <td data-label="시각">{dateTimeText(log.created_at)}</td>
                  <td data-label="요청한 회원 번호">{log.user_id}</td>
                  <td data-label="대상 회원 번호">{log.target_id ?? '없음'}</td>
                  <td data-label="접속 IP">{log.ip ?? '기록 없음'}</td>
                  <td className="admin-table__status">
                    <span className={`admin-badge ${result.className}`}>{result.text}</span>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      )}
      {!list.isLoading && !list.error && list.items.length === 0 && (
        <p className="meal-status">조건에 맞는 접속기록이 없어요.</p>
      )}
      <ListStatus {...list} onMore={() => void list.loadMore()} onRetry={() => setQuery({ ...query })} />
    </>
  )
}
