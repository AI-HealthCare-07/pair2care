// 흐름마다 단계별 인원, 비율, 횟수 막대. 대시보드 카드와 이용 현황 상세의 "기간 전체"가 같이 씀
import type { UsageFlow } from './usageFlows'

export default function UsageSteps({ flows }: { flows: UsageFlow[] }) {
  return (
    <div className="admin-usage">
      {flows.map((flow) => (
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
  )
}
