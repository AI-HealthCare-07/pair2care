// frontend/src/pages/AdminHomePage.tsx
// 백오피스 대시보드 (/admin, api.md 14-0). 처리할 일, 회원 현황, 관리자 현황, 이용 현황 숫자와 바로가기.
// 개수만이라 조회 관리자도 봄. 바로가기는 그 화면을 열 수 있는 역할에게만 보임 (서버도 403). 관리자 현황은 총괄만.
// 일반 회원은 서버가 403 → 홈으로 (관리자 화면이 있다는 것도 안 알림)
import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import type { AdminSummary } from '../api/admin'
import { adminApi } from '../api/adminApi'
import { dateInSeoul } from '../api/challenges'
import { MealApiError } from '../api/meals'
import type { AdminRole } from '../api/users'
import { useAuth } from '../auth/useAuth'
import Button from '../components/common/Button'
import TopBar from '../components/common/TopBar'
import AdminTabs from '../components/admin/AdminTabs'
import UsageCard from '../components/admin/UsageCard'
import { ROLE_TEXT } from '../components/admin/adminMember'
import chevronIcon from '../assets/icon-chevron-down.svg'
import '../components/meal/meal.css'
import '../components/admin/admin.css'

export default function AdminHomePage() {
  const navigate = useNavigate()
  const { state } = useAuth()
  const role = state.status === 'authed' ? state.me.admin_role : null
  const isSuper = role === 'SUPER_ADMIN'
  const canLabel = isSuper || role === 'ADMIN'
  // joinedOn : 숫자를 받은 날. 자정을 넘겨 눌러도 카드와 같은 날짜의 목록을 엶
  const [loaded, setLoaded] = useState<{ summary: AdminSummary; joinedOn: string } | null>(null)
  const [hasError, setHasError] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const summary = loaded?.summary

  useEffect(() => {
    let ignore = false
    const joinedOn = dateInSeoul()
    adminApi.summary().then(
      (data) => {
        if (!ignore) setLoaded({ summary: data, joinedOn })
      },
      (err: unknown) => {
        if (ignore) return
        if (err instanceof MealApiError && err.status === 403) navigate('/home', { replace: true })
        else setHasError(true)
      },
    )
    return () => {
      ignore = true
    }
  }, [attempt, navigate])

  const deletionTask = summary && {
    title: '삭제 요청',
    count: summary.deletion_requests,
    unit: '건',
    note: summary.mail_check_count
      ? `그중 완료 메일을 확인할 요청 ${summary.mail_check_count}건`
      : '계정과 건강 기록을 지우고 메일로 알려요',
    to: '/admin/deletions',
    canOpen: isSuper,
    isUrgent: true,
  }
  const labelTasks = summary && [
    {
      title: '사진 라벨링',
      count: summary.unlabeled_meals,
      unit: '장',
      note: `정답을 안 단 사진이에요. 모델과 선택이 다른 사진 ${summary.mismatch_meals}장, 정답 단 사진 ${summary.labeled_meals}장`,
      to: '/admin/meals',
      canOpen: canLabel,
    },
    {
      title: '새 음식 후보',
      count: summary.candidates_without_nutrition,
      unit: '개',
      note: `모델이 모르는 음식 ${summary.food_candidates}개 중 영양 정보가 없는 음식`,
      to: '/admin/foods',
      canOpen: canLabel,
    },
  ]
  // 총괄은 되돌릴 수 없는 삭제 요청을 먼저, 나머지는 사진부터
  const tasks: Task[] | null | undefined =
    deletionTask && labelTasks && (isSuper ? [deletionTask, ...labelTasks] : [...labelTasks, deletionTask])
  const hasNothingToDo = canLabel && tasks?.every((task) => !task.canOpen || task.count === 0)

  return (
    <div className="meal-screen admin-screen">
      <TopBar title="백오피스" onBack={() => navigate('/home')} />
      <main className="meal-page admin-page">
        <AdminTabs />
        {hasError && (
          <>
            <p className="meal-status meal-status--error" role="alert">
              현황을 불러오지 못했어요. 다시 시도해 주세요.
            </p>
            <Button
              variant="secondary"
              fullWidth
              className="admin-page__more"
              onClick={() => {
                setHasError(false)
                setAttempt((n) => n + 1)
              }}
            >
              다시 시도
            </Button>
          </>
        )}
        {!summary && !hasError && (
          <p className="meal-status" role="status">
            불러오고 있어요.
          </p>
        )}
        {tasks && (
          <section className="admin-card admin-panel" aria-labelledby="admin-tasks">
            <h2 id="admin-tasks" className="admin-panel__title">
              {canLabel ? '처리할 일' : '운영 현황'}
            </h2>
            {hasNothingToDo && <p className="admin-panel__note">지금 처리할 일이 없어요.</p>}
            {!canLabel && <p className="admin-panel__note">조회 관리자는 개수만 볼 수 있어요.</p>}
            <ul className="admin-tasks">
              {tasks.map((task) => (
                <li key={task.to}>
                  <TaskRow {...task} />
                </li>
              ))}
            </ul>
          </section>
        )}
        {summary && (
          <div className="admin-grid admin-grid--stats">
            <section className="admin-card admin-panel" aria-labelledby="admin-member-stats">
              <h2 id="admin-member-stats" className="admin-panel__title">
                회원 현황
              </h2>
              <p className="admin-panel__note">팀 테스트 계정과 관리자는 빼고 세어요.</p>
              <div className="admin-numbers">
                <NumberCell
                  value={summary.member_count}
                  label="일반 회원"
                  to={isSuper ? '/admin/members' : undefined}
                />
                <NumberCell
                  value={summary.joined_today_count}
                  label="그중 오늘 가입"
                  to={isSuper ? '/admin/members' : undefined}
                  state={{ joinedOn: loaded?.joinedOn }}
                />
              </div>
            </section>
            {isSuper && summary.manager_counts && (
              <section className="admin-card admin-panel" aria-labelledby="admin-manager-stats">
                <h2 id="admin-manager-stats" className="admin-panel__title">
                  관리자 현황
                </h2>
                <p className="admin-panel__note">숫자를 누르면 그 역할만 모아 봐요.</p>
                <div className="admin-numbers">
                  {(Object.entries(summary.manager_counts) as [AdminRole, number][]).map(([managerRole, count]) => (
                    <NumberCell
                      key={managerRole}
                      value={count}
                      label={ROLE_TEXT[managerRole]}
                      to="/admin/managers"
                      state={{ role: managerRole }}
                    />
                  ))}
                </div>
              </section>
            )}
          </div>
        )}
        {summary && <UsageCard usage={summary.usage} />}
      </main>
    </div>
  )
}

interface Task {
  title: string
  count: number
  unit: string
  note: string
  to: string
  /** 이 역할이 그 화면을 열 수 있음 */
  canOpen: boolean
  isUrgent?: boolean
}

/** 처리할 일 한 줄. 열 수 있으면 줄 전체가 링크 */
function TaskRow({ title, count, unit, note, to, canOpen, isUrgent = false }: Task) {
  const tone = count === 0 ? '' : isUrgent ? ' is-urgent' : ' is-waiting'
  const body = (
    <>
      <span className="admin-task__text">
        <span className="admin-task__title">{title}</span>
        <span className="admin-task__note">{note}</span>
      </span>
      <span className={`admin-task__count${tone}`}>
        {count}
        {unit}
      </span>
      {canOpen && <img className="admin-task__go" src={chevronIcon} width={20} height={20} alt="" />}
    </>
  )
  return canOpen ? (
    <Link className="admin-task" to={to}>
      {body}
    </Link>
  ) : (
    <div className="admin-task">{body}</div>
  )
}

/** 숫자 한 칸. to가 있으면 칸 전체가 링크 */
function NumberCell({ value, label, to, state }: { value: number; label: string; to?: string; state?: object }) {
  const body = (
    <>
      <span className="admin-number__label">{label}</span>
      <span className="admin-number__value">
        {value}
        <span className="admin-number__unit">명</span>
      </span>
    </>
  )
  return to ? (
    <Link className="admin-number" to={to} state={state}>
      {body}
    </Link>
  ) : (
    <div className="admin-number">{body}</div>
  )
}
