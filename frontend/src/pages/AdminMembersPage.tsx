// frontend/src/pages/AdminMembersPage.tsx
// 백오피스 회원 현황과 상세 (/admin/members/:id?, api.md 14-7 ~ 14-9). 총괄만, 조회만.
// 목록과 상세가 한 화면이라 상세를 닫거나 뒤로 가면 조건과 스크롤이 그대로임. 검색어는 메모리에만 둠 (주소, 저장소에 안 남김)
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { useLocation, useNavigate, useParams } from 'react-router-dom'
import type { MemberQuery } from '../api/admin'
import { adminApi } from '../api/adminApi'
import Button from '../components/common/Button'
import Chip from '../components/common/Chip'
import Input from '../components/common/Input'
import Select from '../components/common/Select'
import TopBar from '../components/common/TopBar'
import AdminTabs from '../components/admin/AdminTabs'
import ListStatus from '../components/admin/ListStatus'
import MemberDetailPanel from '../components/admin/MemberDetailPanel'
import { dateText, EMPTY_FORM, MEMBER_STATUS, toQuery, type MemberForm } from '../components/admin/adminMember'
import { usePagedList } from '../components/admin/usePagedList'
import '../components/meal/meal.css'
import '../components/admin/admin.css'

const SEARCH_BY = [
  { value: 'nickname', label: '닉네임' },
  { value: 'member_id', label: '회원 번호' },
]
const openButtonId = (id: string | number) => `member-open-${id}`

export default function AdminMembersPage() {
  const navigate = useNavigate()
  const location = useLocation()
  const { id } = useParams()
  // 대시보드의 "오늘 가입" 카드가 넘긴 날짜
  const [form, setForm] = useState<MemberForm>(() => {
    const day = (location.state as { joinedOn?: string } | null)?.joinedOn ?? ''
    return { ...EMPTY_FORM, from: day, to: day }
  })
  const [query, setQuery] = useState<MemberQuery>(() => {
    const result = toQuery(form)
    return 'query' in result ? result.query : { kind: 'MEMBER' }
  })
  const [problem, setProblem] = useState<{ problem: string; field: 'text' | 'date' } | null>(null)
  const load = useCallback((cursor: number | null) => adminApi.listMembers(query, cursor), [query])
  const list = usePagedList(load, '회원을 불러오지 못했어요.')

  // 상세를 닫으면 누른 버튼으로 초점을 돌려줌
  const lastId = useRef(id)
  useEffect(() => {
    if (!id && lastId.current) document.getElementById(openButtonId(lastId.current))?.focus({ preventScroll: true })
    lastId.current = id
  }, [id])

  const change = (next: Partial<MemberForm>) => {
    setForm((prev) => ({ ...prev, ...next }))
    setProblem(null)
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    const result = toQuery(form)
    if ('problem' in result) setProblem(result)
    else setQuery(result.query)
  }

  function reset() {
    setForm(EMPTY_FORM)
    setProblem(null)
    setQuery({ kind: EMPTY_FORM.kind })
  }

  function open(memberId: number) {
    navigate(`/admin/members/${memberId}`, {
      replace: Boolean(id), // 상세끼리 옮겨도 뒤로 가기 한 번에 목록으로
      state: id ? location.state : { fromList: true },
      preventScrollReset: window.matchMedia('(min-width: 900px)').matches, // 목록 옆에 뜰 때는 보던 위치 그대로
    })
  }

  function close() {
    if ((location.state as { fromList?: boolean } | null)?.fromList) navigate(-1)
    else navigate('/admin/members', { replace: true }) // 상세 주소로 바로 들어온 경우
  }

  return (
    <div className="meal-screen admin-screen">
      <TopBar title="백오피스" onBack={id ? close : () => navigate('/home')} />
      <main className={`meal-page admin-page${id ? ' admin-page--detail' : ''}`}>
        <AdminTabs />
        <div className="admin-split">
          <div className="admin-split__list">
            <form className="admin-card admin-filter" onSubmit={submit} noValidate>
              <div className="admin-filter__search">
                <Select
                  aria-label="검색 기준"
                  placeholder="검색 기준"
                  options={SEARCH_BY}
                  value={form.by}
                  onChange={(by) => change({ by: by as MemberForm['by'] })}
                />
                <Input
                  label="검색어"
                  hideLabel
                  value={form.text}
                  maxLength={50}
                  inputMode={form.by === 'member_id' ? 'numeric' : undefined}
                  autoComplete="off"
                  placeholder={form.by === 'member_id' ? '예: 41' : '예: 걷기'}
                  error={problem?.field === 'text' ? problem.problem : undefined}
                  onChange={(e) => change({ text: e.target.value })}
                />
              </div>
              <div className="admin-filter__dates">
                <Input
                  label="가입일 시작"
                  type="date"
                  value={form.from}
                  error={problem?.field === 'date' ? problem.problem : undefined}
                  onChange={(e) => change({ from: e.target.value })}
                />
                <Input label="가입일 끝" type="date" value={form.to} onChange={(e) => change({ to: e.target.value })} />
              </div>
              <div className="admin-card__quick" role="radiogroup" aria-label="계정 구분">
                {(['MEMBER', 'TEST'] as const).map((kind) => (
                  <Chip
                    key={kind}
                    mode="radio"
                    className="admin-chip"
                    selected={form.kind === kind}
                    onClick={() => change({ kind })}
                  >
                    {kind === 'MEMBER' ? '일반 회원' : '팀 테스트'}
                  </Chip>
                ))}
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
                <caption className="ui-visually-hidden">회원 목록, 최근 가입순</caption>
                <thead>
                  <tr>
                    <th scope="col">회원 번호</th>
                    <th scope="col">닉네임</th>
                    <th scope="col">이메일</th>
                    <th scope="col" className="admin-table__extra">가입일</th>
                    <th scope="col" className="admin-table__extra">마지막 로그인</th>
                    <th scope="col">상태</th>
                    <th scope="col">
                      <span className="ui-visually-hidden">상세</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {list.items.map((member) => (
                    <tr key={member.id} className={String(member.id) === id ? 'is-selected' : undefined}>
                      <td data-label="회원 번호">{member.id}</td>
                      <td className="admin-table__name">{member.nickname}</td>
                      <td data-label="이메일">{member.email}</td>
                      <td data-label="가입일" className="admin-table__extra">
                        {dateText(member.created_at)}
                      </td>
                      <td data-label="마지막 로그인" className="admin-table__extra">
                        {dateText(member.last_login)}
                      </td>
                      <td className="admin-table__status">
                        <span className={`admin-badge ${MEMBER_STATUS[member.status].className}`}>
                          {MEMBER_STATUS[member.status].text}
                        </span>
                      </td>
                      <td className="admin-table__action">
                        <button
                          type="button"
                          id={openButtonId(member.id)}
                          className="admin-table__open"
                          aria-label={`${member.id}번 회원 상세 보기`}
                          onClick={() => open(member.id)}
                        >
                          상세 보기
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            {!list.isLoading && !list.error && list.items.length === 0 && (
              <>
                <p className="meal-status">조건에 맞는 회원이 없어요.</p>
                <Button variant="secondary" fullWidth className="admin-page__more" onClick={reset}>
                  조건 초기화
                </Button>
              </>
            )}
            <ListStatus {...list} onMore={() => void list.loadMore()} onRetry={() => setQuery({ ...query })} />
          </div>
          {id && <MemberDetailPanel key={id} id={id} onClose={close} />}
        </div>
      </main>
    </div>
  )
}
