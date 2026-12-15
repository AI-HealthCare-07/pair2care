// frontend/src/components/prediction/CompareCard.tsx
// S-09 "지난번과 비교" 카드 (S-11 재설문 뒤). 질환 카드 바로 아래.
// 높아지거나 낮아진 질환만 소제목으로 (요인 카드와 같은 모양). 그런 질환이 없으면 카드를 안 그림.
// 처음 계산한 결과면(지난번이 없음) 다음 재설문 때 비교한다는 안내만 (화면 개선안 M04, 12/15)
// 문구는 기록 탭 추이 카드와 같은 상수 (CHANGE_TITLE, 12/1, 12/9 성은 님). 달라진 응답은 항목별 줄 ChangeList (12/4 현지 님)

import { CHANGE_TITLE } from '../../records/riskTrend'
import ChangeList from '../common/ChangeList'
import { COMPARE_FIRST_NOTE, COMPARE_TITLE, DISEASE_LABEL } from '../../prediction/labels'
import type { CompareGroup } from '../../prediction/compare'
import './prediction.css'

export default function CompareCard({ groups, isFirst }: { groups: CompareGroup[]; isFirst: boolean }) {
  if (groups.length === 0 && !isFirst) return null
  return (
    <section className="pred-card" aria-labelledby="pred-compare-title">
      <h3 className="pred-card__name" id="pred-compare-title">
        {COMPARE_TITLE}
      </h3>
      {groups.length === 0 && <p className="pred-compare__first">{COMPARE_FIRST_NOTE}</p>}
      {groups.map((group) => (
        <div className="pred-factors__group" key={group.disease}>
          <h4 className="pred-factors__disease">{DISEASE_LABEL[group.disease]}</h4>
          <p className="pred-compare__title">{CHANGE_TITLE[group.change]}</p>
          <ChangeList rows={group.changes} />
        </div>
      ))}
    </section>
  )
}
