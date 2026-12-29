// 이용 현황 상세의 날짜별 인원 막대와 표 (api.md 14-15). 흐름 하나에 카드 하나
// 라이브러리 없이 CSS 막대 : 하루에 막대 하나라 90일도 폰에 들어감. 정확한 숫자는 표에서 봄
import type { UsageDetail } from '../../api/admin'
import { dayText, type UsageFlow } from './usageFlows'

export default function UsageDaily({ flow, daily }: { flow: UsageFlow; daily: UsageDetail['daily'] }) {
  // 뒤 단계를 한 사람은 앞 단계에도 들어 있어서, 첫 단계가 0명이면 이 흐름은 기록이 없음
  const isEmpty = flow.steps[0].members === 0
  const top = Math.max(1, ...daily.map((day) => day.steps[flow.steps[0].step].member_count))
  return (
    <section className="admin-card admin-panel" aria-label={`${flow.title}, 날짜별`}>
      <h2 className="admin-panel__title">{flow.title}, 날짜별</h2>
      {isEmpty ? (
        <p className="admin-panel__note">이 기간에는 아직 기록이 없어요.</p>
      ) : (
        <>
          {flow.steps.map(({ step, label }) => {
            const most = Math.max(...daily.map((day) => day.steps[step].member_count))
            return (
              <div key={step} className="admin-daily">
                <p className="admin-daily__head">
                  {label} <span>가장 많은 날 {most}명</span>
                </p>
                <div className="admin-daily__bars" role="img" aria-label={`${label} 날짜별 인원, 가장 많은 날 ${most}명`}>
                  {daily.map(({ date, steps }) => {
                    const { member_count: members, use_count: uses } = steps[step]
                    return (
                      <span key={date} title={`${dayText(date)}, ${members}명, ${uses}번`}>
                        <span style={{ height: `${(members / top) * 100}%` }} />
                      </span>
                    )
                  })}
                </div>
              </div>
            )
          })}
          <p className="admin-daily__axis" aria-hidden="true">
            <span>{dayText(daily[0].date)}</span>
            <span>오늘</span>
          </p>
          <details className="admin-daily__details">
            <summary>날짜별 숫자 표로 보기</summary>
            <p className="admin-panel__note">
              뒤 단계를 한 사람은 앞 단계도 한 것으로 세어요. 앞 단계 기록이 빠진 날은 횟수가 인원보다 적을 수 있어요.
            </p>
            <table className="admin-daily__table">
              <caption className="ui-visually-hidden">{flow.title} 날짜별 인원과 횟수, 최근 순</caption>
              <thead>
                <tr>
                  <th scope="col">날짜</th>
                  {flow.steps.map(({ step, label }) => (
                    <th key={step} scope="col">
                      {label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {[...daily].reverse().map(({ date, steps }) => (
                  <tr key={date}>
                    <th scope="row">{dayText(date)}</th>
                    {flow.steps.map(({ step }) => (
                      <td key={step}>
                        {steps[step].member_count}명, {steps[step].use_count}번
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
        </>
      )}
    </section>
  )
}
