// frontend/src/pages/AdminDeletionsPage.tsx
// 백오피스 계정 삭제 요청 (api.md 14-5, 14-6, 12/22). 총괄만 (서버가 403이면 홈으로)
import { useCallback, useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import type { DeletionRequest } from '../api/admin'
import { adminApi } from '../api/adminApi'
import { MealApiError } from '../api/meals'
import TopBar from '../components/common/TopBar'
import AdminTabs from '../components/admin/AdminTabs'
import DeletionRequestCard from '../components/admin/DeletionRequestCard'
import '../components/meal/meal.css'
import '../components/admin/admin.css'

export default function AdminDeletionsPage() {
  const navigate = useNavigate()
  const { hash } = useLocation()
  const [items, setItems] = useState<DeletionRequest[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(
    () =>
      adminApi.listDeletionRequests().then(
        (list) => {
          setItems(list)
          setError(null)
        },
        (err: unknown) => {
          if (err instanceof MealApiError && err.status === 403) navigate('/home', { replace: true }) // 관리자 화면이 있다는 것도 안 알림
          else setError(err instanceof MealApiError ? err.message : '요청을 불러오지 못했어요.')
        },
      ),
    [navigate],
  )

  useEffect(() => {
    void load()
  }, [load])

  // 회원 상세의 "삭제 요청 보기"(#deletion-번호)로 왔으면 그 카드로. 목록을 받은 뒤 한 번만
  const isLoaded = items !== null
  useEffect(() => {
    const card = isLoaded && hash ? document.getElementById(hash.slice(1)) : null
    card?.scrollIntoView({ block: 'center' })
    card?.focus({ preventScroll: true })
  }, [isLoaded, hash])

  return (
    <div className="meal-screen admin-screen">
      <TopBar title="삭제 요청" onBack={() => navigate('/my')} />
      <main className="meal-page admin-page">
        <AdminTabs />
        <p className="admin-page__intro">
          마이 화면에서 들어온 계정 삭제 요청이에요.
          <br />
          처리하면 계정과 건강 기록, 식단 사진을 지우고, 끝나면 가입한 이메일로 알려요.
          <br />
          짝꿍의 챌린지와 기록은 그대로 남아요.
        </p>
        {error && (
          <p className="meal-status meal-status--error" role="alert">
            {error}
          </p>
        )}
        {items === null && !error && <p className="meal-status">불러오고 있어요.</p>}
        {items?.length === 0 && <p className="meal-status">들어온 삭제 요청이 없어요.</p>}
        <div className="admin-grid">
          {items?.map((item) => (
            <DeletionRequestCard key={item.id} item={item} onChanged={load} />
          ))}
        </div>
      </main>
    </div>
  )
}
