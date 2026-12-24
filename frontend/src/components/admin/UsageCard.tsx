// 백오피스 대시보드의 이용 현황 카드 (api.md 14-0 usage). 합친 숫자만이라 조회 관리자도 봄
import { Link } from 'react-router-dom'
import type { UsageSummary } from '../../api/admin'
import UsageSteps from './UsageSteps'
import { dayText, usageFlows } from './usageFlows'

export default function UsageCard({ usage }: { usage: UsageSummary }) {
  return (
    <section className="admin-card admin-panel" aria-labelledby="admin-usage">
      <h2 id="admin-usage" className="admin-panel__title">
        이용 현황
      </h2>
      <p className="admin-panel__note">
        {dayText(usage.since)}부터 오늘까지, 이용 기록에 동의한 회원 {usage.agreed_count}명만 세어요. 비율은 첫 단계를 한 사람 기준이에요.
      </p>
      <UsageSteps flows={usageFlows(usage.steps)} />
      <Link className="admin-usage__link" to="/admin/usage">
        날짜별로 보기
      </Link>
    </section>
  )
}
