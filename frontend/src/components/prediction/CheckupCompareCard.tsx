// frontend/src/components/prediction/CheckupCompareCard.tsx
// S-09 "지난 검진과 비교" 카드. 검진을 저장하고 왔을 때만, 저장 안내 줄 바로 아래 (6주차 멘토링 뒤, 12/23)
// 관리 지수가 검진으로 바뀌지 않는다는 말은 바로 위 안내 줄(CHECKUP_SAVED_NOTICE)에 있어서 여기서 또 적지 않음
import type { CheckupComparison } from '../../checkup/compareCheckups'
import { CHECKUP_COMPARE_TITLE } from '../../prediction/labels'
import ChangeList from '../common/ChangeList'
import './prediction.css'

const dotted = (day: string) => day.replaceAll('-', '.')

export default function CheckupCompareCard({ comparison }: { comparison: CheckupComparison }) {
  return (
    <section className="pred-card" aria-labelledby="pred-checkup-compare-title">
      <h3 className="pred-card__name" id="pred-checkup-compare-title">
        {CHECKUP_COMPARE_TITLE}
      </h3>
      <ChangeList title={`${dotted(comparison.before)} → ${dotted(comparison.after)}`} rows={comparison.rows} />
    </section>
  )
}
