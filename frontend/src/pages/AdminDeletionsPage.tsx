// frontend/src/pages/AdminDeletionsPage.tsx
// 백오피스 계정 삭제 요청 (api.md 14-5, 14-6, 12/22). 총괄만 (서버가 403이면 홈으로)
import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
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
  const [items, setItems] = useState<DeletionRequest[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  const isMounted = useRef(true) // 화면을 떠난 뒤 온 응답이 다른 화면을 홈으로 바꾸지 않게

  const load = useCallback(
    () =>
      adminApi.listDeletionRequests().then(
        (list) => {
          if (!isMounted.current) return
          setItems(list)
          setError(null)
        },
        (err: unknown) => {
          if (!isMounted.current) return
          if (err instanceof MealApiError && err.status === 403) navigate('/home', { replace: true }) // 관리자 화면이 있다는 것도 안 알림
          else setError(err instanceof MealApiError ? err.message : '요청을 불러오지 못했어요.')
        },
      ),
    [navigate],
  )

  useEffect(() => {
    isMounted.current = true
    void load()
    return () => {
      isMounted.current = false
    }
  }, [load])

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
