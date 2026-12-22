// frontend/src/pages/AdminHomePage.tsx
// 백오피스 대시보드 (/admin, api.md 14-0). 처리할 일, 회원 현황, 관리자 현황 숫자와 바로가기.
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
import { ROLE_TEXT } from '../components/admin/adminMember'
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

  const deletionCard = summary && {
    id: 'admin-deletions',
    title: '삭제 요청',
    value: summary.deletion_requests,
    unit: '건',
    label: '처리할 계정 삭제 요청',
    note: summary.mail_check_count
      ? `그중 완료 메일을 확인할 요청 ${summary.mail_check_count}건`
      : '계정과 건강 기록을 지우고 요청한 사람에게 메일로 알려요',
    to: '/admin/deletions',
    canOpen: isSuper,
    action: '처리하러 가기',
  }
  const labelCards = summary && [
    {
      id: 'admin-meals',
      title: '사진 라벨링',
      value: summary.unlabeled_meals,
      unit: '장',
      label: '정답을 안 단 팀 테스트 사진',
      note: `그중 모델과 사용자 선택이 다른 사진 ${summary.mismatch_meals}장, 정답 단 사진 ${summary.labeled_meals}장`,
      to: '/admin/meals',
      canOpen: canLabel,
      action: '라벨 달러 가기',
    },
    {
      id: 'admin-foods',
      title: '새 음식 후보',
      value: summary.candidates_without_nutrition,
      unit: '개',
      label: '영양 정보가 없는 음식',
      note: `모델이 모르는 음식 ${summary.food_candidates}개 중`,
      to: '/admin/foods',
      canOpen: canLabel,
      action: '영양 정보 넣으러 가기',
    },
  ]
  // 총괄은 되돌릴 수 없는 삭제 요청을 먼저, 나머지는 사진부터
  const cards = deletionCard && labelCards && (isSuper ? [deletionCard, ...labelCards] : [...labelCards, deletionCard])
  const hasNothingToDo = canLabel && cards?.every((card) => !card.canOpen || card.value === 0)

  return (
    <div className="meal-screen admin-screen">
      <TopBar title="백오피스" onBack={() => navigate('/my')} />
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
        {cards && (
          <>
            <h2 className="admin-section">{canLabel ? '처리할 일' : '운영 현황'}</h2>
            {hasNothingToDo && <p className="admin-page__intro">지금 처리할 일이 없어요.</p>}
            {!canLabel && <p className="admin-page__intro">조회 관리자는 개수만 볼 수 있어요.</p>}
          </>
        )}
        <div className="admin-grid">
          {cards?.map((card) => (
            <section key={card.to} className="admin-card admin-stat" aria-labelledby={`${card.id}-title`}>
              <h3 id={`${card.id}-title`} className="admin-card__title">
                {card.title}
              </h3>
              <p className="admin-stat__value">
                {card.value}
                <span className="admin-stat__unit">{card.unit}</span>
              </p>
              <p className="admin-stat__label">{card.label}</p>
              <p className="admin-stat__note">{card.note}</p>
              {card.canOpen && (
                <Link className="ui-btn ui-btn--primary ui-btn--full" to={card.to}>
                  {card.action}
                </Link>
              )}
            </section>
          ))}
        </div>
        {summary && (
          <>
            <h2 className="admin-section">회원 현황</h2>
            <div className="admin-grid admin-grid--pair">
              <NumberCard
                value={summary.member_count}
                label="현재 일반 회원"
                to={isSuper ? '/admin/members' : undefined}
              />
              <NumberCard
                value={summary.joined_today_count}
                label="현재 회원 중 오늘 가입"
                to={isSuper ? '/admin/members' : undefined}
                state={{ joinedOn: loaded?.joinedOn }}
              />
            </div>
            <p className="admin-page__intro admin-page__foot">팀 테스트 계정과 관리자는 빼고 세어요.</p>
          </>
        )}
        {isSuper && summary?.manager_counts && (
          <>
            <h2 className="admin-section">관리자 현황</h2>
            <div className="admin-grid admin-grid--three">
              {(Object.entries(summary.manager_counts) as [AdminRole, number][]).map(([managerRole, count]) => (
                <NumberCard
                  key={managerRole}
                  value={count}
                  label={ROLE_TEXT[managerRole]}
                  to="/admin/managers"
                  state={{ role: managerRole }}
                />
              ))}
            </div>
          </>
        )}
      </main>
    </div>
  )
}

/** 작은 숫자 카드. to가 있으면 카드 전체가 링크 */
function NumberCard({ value, label, to, state }: { value: number; label: string; to?: string; state?: object }) {
  const body = (
    <>
      <span className="admin-number__label">{label}</span>
      <span className="admin-number__value">
        {value}
        <span className="admin-stat__unit">명</span>
      </span>
    </>
  )
  return to ? (
    <Link className="admin-card admin-number" to={to} state={state}>
      {body}
    </Link>
  ) : (
    <p className="admin-card admin-number">{body}</p>
  )
}
