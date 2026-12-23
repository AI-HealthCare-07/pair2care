// frontend/src/components/common/ChangeList.tsx
// "달라진 응답" 항목별 줄 (이름 | 전 → 후). 기록 탭 추이 카드와 S-09 지난번과 비교에서 같이 씀 (12/4 현지 님 제안)
// 한 문단에 · 로 이어 쓰면 읽기 어려워서 표처럼 한 줄씩. 바뀐 뒤 값만 굵게
// 값은 각각 줄바꿈 없이 묶어서 "월 1회 미 / 만"처럼 끊기지 않게, 화살표는 화면 읽기에서 "에서"로 읽힘 (#266 현지 님 리뷰)
import type { ChangeRow } from '../../records/riskTrend'
import './common.css'

export default function ChangeList({ rows, title = '달라진 응답' }: { rows: ChangeRow[]; title?: string }) {
  return (
    <div className="change-list">
      <p className="change-list__title">{title}</p>
      <dl>
        {rows.map((row) => (
          <div className="change-list__row" key={row.name}>
            <dt>{row.name}</dt>
            <dd>
              <span className="change-list__value">{row.before}</span>
              <span aria-hidden="true"> → </span>
              <span className="ui-visually-hidden">에서 </span>
              <strong className="change-list__value">{row.after}</strong>
            </dd>
          </div>
        ))}
      </dl>
    </div>
  )
}
