// frontend/src/pages/AdminHomePage.tsx
// 백오피스 메인 (/admin, api.md 14-0). 할 일 개수 카드와 화면 바로가기.
// 개수만이라 조회 관리자도 봄. 바로가기는 사진을 보는 화면이라 총괄, 운영 관리자에게만 보임 (서버도 403). 삭제 요청은 총괄만.
// 일반 회원은 서버가 403 → 홈으로 (관리자 화면이 있다는 것도 안 알림)
import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import type { AdminSummary } from '../api/admin'
import { adminApi } from '../api/adminApi'
import { MealApiError } from '../api/meals'
import { useAuth } from '../auth/useAuth'
import TopBar from '../components/common/TopBar'
import AdminTabs from '../components/admin/AdminTabs'
import '../components/meal/meal.css'
import '../components/admin/admin.css'

export default function AdminHomePage() {
  const navigate = useNavigate()
  const { state } = useAuth()
  const role = state.status === 'authed' ? state.me.admin_role : null
  const canLabel = role === 'SUPER_ADMIN' || role === 'ADMIN'
  const [summary, setSummary] = useState<AdminSummary | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let ignore = false
    adminApi.summary().then(
      (data) => {
        if (!ignore) setSummary(data)
      },
      (err: unknown) => {
        if (ignore) return
        if (err instanceof MealApiError && err.status === 403) navigate('/home', { replace: true })
        else setError(err instanceof MealApiError ? err.message : '요약을 불러오지 못했어요.')
      },
    )
    return () => {
      ignore = true
    }
  }, [navigate])

  const cards = summary && [
    {
      id: 'admin-meals',
      title: '사진 라벨링',
      value: summary.unlabeled_meals,
      unit: '장',
      label: '정답을 안 단 사진',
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
    {
      id: 'admin-deletions',
      title: '삭제 요청',
      value: summary.deletion_requests,
      unit: '건',
      label: '처리할 계정 삭제 요청',
      note: '계정과 건강 기록을 지우고 요청한 사람에게 메일로 알려요',
      to: '/admin/deletions',
      canOpen: role === 'SUPER_ADMIN',
      action: '처리하러 가기',
    },
  ]

  return (
    <div className="meal-screen admin-screen">
      <TopBar title="백오피스" onBack={() => navigate('/my')} />
      <main className="meal-page admin-page">
        <AdminTabs />
        <p className="admin-page__intro">
          팀 테스트 계정의 식단 사진 기준이에요. 모델이 틀린 사진에 정답을 달고, 모델이 모르는 음식의 영양 정보를 모아요.
        </p>
        {error && (
          <p className="meal-status meal-status--error" role="alert">
            {error}
          </p>
        )}
        {!summary && !error && <p className="meal-status">불러오고 있어요.</p>}
        <div className="admin-grid">
          {cards?.map((card) => (
            <section key={card.to} className="admin-card admin-stat" aria-labelledby={`${card.id}-title`}>
              <h2 id={`${card.id}-title`} className="admin-card__title">
                {card.title}
              </h2>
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
        {summary && !canLabel && <p className="meal-status">조회 관리자는 개수만 볼 수 있어요.</p>}
      </main>
    </div>
  )
}
