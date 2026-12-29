// frontend/src/pages/AdminUsagePage.tsx
// 백오피스 이용 현황 상세 (/admin/usage, api.md 14-15). 대시보드 카드에서 들어옴. 기간 전체와 날짜별 숫자
// 합친 숫자만이라 조회 관리자도 봄. 일반 회원은 서버가 403 → 홈으로 (대시보드와 같음)
import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import type { UsageDetail, UsagePeriod } from '../api/admin'
import { adminApi } from '../api/adminApi'
import { MealApiError } from '../api/meals'
import AdminTabs from '../components/admin/AdminTabs'
import UsageDaily from '../components/admin/UsageDaily'
import UsageSteps from '../components/admin/UsageSteps'
import { dayText, usageFlows } from '../components/admin/usageFlows'
import Button from '../components/common/Button'
import Chip from '../components/common/Chip'
import TopBar from '../components/common/TopBar'
import '../components/meal/meal.css'
import '../components/admin/admin.css'

const PERIODS: UsagePeriod[] = [7, 30, 90]

export default function AdminUsagePage() {
  const navigate = useNavigate()
  const [days, setDays] = useState<UsagePeriod>(7)
  const [usage, setUsage] = useState<UsageDetail | null>(null)
  const [hasError, setHasError] = useState(false)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let ignore = false
    adminApi.usage(days).then(
      (data) => {
        if (!ignore) setUsage(data)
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
  }, [days, attempt, navigate])

  /** 다른 기간의 숫자가 남아 보이지 않게 비우고 다시 받음 */
  function load(next: UsagePeriod) {
    setUsage(null)
    setHasError(false)
    setDays(next)
    setAttempt((n) => n + 1)
  }

  const flows = usage && usageFlows(usage.steps)
  return (
    <div className="meal-screen admin-screen">
      <TopBar title="백오피스" onBack={() => navigate('/admin')} />
      <main className="meal-page admin-page">
        <AdminTabs />
        <Link className="admin-usage__link" to="/admin">
          대시보드로
        </Link>
        <div className="admin-page__filters" role="radiogroup" aria-label="기간 고르기">
          {PERIODS.map((period) => (
            <Chip key={period} mode="radio" selected={days === period} onClick={() => load(period)}>
              {period}일
            </Chip>
          ))}
        </div>
        {hasError && (
          <>
            <p className="meal-status meal-status--error" role="alert">
              이용 현황을 불러오지 못했어요. 다시 시도해 주세요.
            </p>
            <Button variant="secondary" fullWidth className="admin-page__more" onClick={() => load(days)}>
              다시 시도
            </Button>
          </>
        )}
        {!usage && !hasError && (
          <p className="meal-status" role="status">
            불러오고 있어요.
          </p>
        )}
        {usage && flows && (
          <>
            <section className="admin-card admin-panel" aria-labelledby="admin-usage-total">
              <h2 id="admin-usage-total" className="admin-panel__title">
                이용 현황, 기간 전체
              </h2>
              <p className="admin-panel__note">
                {dayText(usage.since)}부터 오늘까지, 이용 기록에 동의한 회원 {usage.agreed_count}명만 세어요. 여러 날 한 사람도 한 번만
                세고, 비율은 첫 단계를 한 사람 기준이에요.
              </p>
              <UsageSteps flows={flows} />
            </section>
            <p className="admin-page__intro">
              아래 막대는 그날 한 사람 수예요. 같은 사람이 여러 날 하면 날마다 세서, 더해도 기간 전체 인원과 달라요.
            </p>
            {flows.map((flow) => (
              <UsageDaily key={flow.title} flow={flow} daily={usage.daily} />
            ))}
          </>
        )}
      </main>
    </div>
  )
}
