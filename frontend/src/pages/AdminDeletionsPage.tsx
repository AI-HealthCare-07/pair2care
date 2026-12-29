// frontend/src/pages/AdminDeletionsPage.tsx
// 백오피스 계정 삭제 요청 (api.md 14-5, 14-6, 12/22). 총괄만 (서버가 403이면 대시보드로)
import { useCallback, useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import type { DeletionRequest } from '../api/admin'
import { adminApi } from '../api/adminApi'
import TopBar from '../components/common/TopBar'
import AdminTabs from '../components/admin/AdminTabs'
import DeletionRequestCard from '../components/admin/DeletionRequestCard'
import { useAdminError } from '../components/admin/useAdminError'
import '../components/meal/meal.css'
import '../components/admin/admin.css'

// 서버가 안 끝난 요청은 오래된 순, 끝난 요청은 최근 순으로 줌
const GROUPS = [
  { title: '처리할 요청', isDone: false, emptyText: '지금 처리할 요청이 없어요.' },
  { title: '처리 완료', isDone: true, emptyText: null },
]

export default function AdminDeletionsPage() {
  const navigate = useNavigate()
  const toMessage = useAdminError()
  const { hash } = useLocation()
  const [items, setItems] = useState<DeletionRequest[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  const isMounted = useRef(true) // 화면을 떠난 뒤 온 응답이 다른 화면을 대시보드로 바꾸지 않게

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
          setError(toMessage(err, '요청을 불러오지 못했어요.'))
        },
      ),
    [toMessage],
  )

  useEffect(() => {
    isMounted.current = true
    void load()
    return () => {
      isMounted.current = false
    }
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
      <TopBar title="백오피스" onBack={() => navigate('/home')} />
      <main className="meal-page admin-page">
        <AdminTabs />
        <p className="admin-page__intro">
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
        {GROUPS.map(({ title, isDone, emptyText }) => {
          const group = items?.filter((item) => (item.status === 'DONE') === isDone)
          if (!items?.length || !group || (group.length === 0 && !emptyText)) return null
          return (
            <section key={title} className="admin-group" aria-label={title}>
              <h2 className="admin-panel__title">
                {title} <span className="admin-panel__count">{group.length}건</span>
              </h2>
              <div className="admin-card admin-panel">
                {group.length === 0 && <p className="admin-panel__note">{emptyText}</p>}
                {group.map((item) => (
                  <DeletionRequestCard key={item.id} item={item} onChanged={load} />
                ))}
              </div>
            </section>
          )
        })}
      </main>
    </div>
  )
}
