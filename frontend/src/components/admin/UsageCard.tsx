// 백오피스 대시보드의 이용 현황 카드 (api.md 14-0 usage). 합친 숫자만이라 조회 관리자도 봄
import type { UsageSummary } from '../../api/admin'
import { usageFlows } from './usageFlows'

export default function UsageCard({ usage }: { usage: UsageSummary }) {
  const [, month, day] = usage.since.split('-').map(Number)
  return (
    <section className="admin-card admin-panel" aria-labelledby="admin-usage">
      <h2 id="admin-usage" className="admin-panel__title">
        이용 현황
      </h2>
      <p className="admin-panel__note">
        {month}월 {day}일부터 오늘까지, 이용 기록에 동의한 회원 {usage.agreed_count}명만 세어요. 비율은 첫 단계를 한 사람 기준이에요.
      </p>
      <div className="admin-usage">
        {usageFlows(usage.steps).map((flow) => (
          <section key={flow.title} aria-label={flow.title}>
            <h3 className="admin-usage__title">{flow.title}</h3>
            <ul className="admin-usage__steps">
              {flow.steps.map(({ step, label, members, uses, percent }) => (
                <li key={step}>
                  <span className="admin-usage__label">{label}</span>
                  <span className="admin-usage__value">
                    <b>{members}명</b> ({percent}%), {uses}번
                  </span>
                  <span className="admin-usage__track" aria-hidden="true">
                    <span style={{ width: `${percent}%` }} />
                  </span>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </section>
  )
}
