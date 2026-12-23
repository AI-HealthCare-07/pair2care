// frontend/src/components/prediction/CompareCard.tsx
// S-09 "지난번과 비교" 카드 (S-11 재설문 뒤). 질환 카드 바로 아래.
// 높아지거나 낮아진 질환만 소제목으로 (요인 카드와 같은 모양). 그런 질환이 없으면 비교는 안 그림.
// 처음 계산한 결과면(지난번이 없음) 다음 재설문 때 비교한다는 안내만 (화면 개선안 M04, 12/15)
// 문구는 기록 탭 추이 카드와 같은 상수 (CHANGE_TITLE, 12/1, 12/9 성은 님). 달라진 응답은 항목별 줄 ChangeList (12/4 현지 님)
// "그동안 한 챌린지"를 아래에 나란히 (12/23, 멘토링 : 챌린지와 관리 지수의 연결). 원인처럼 말하지 않음 (REQ-NFR-003)
//  - 지수가 그대로라 비교가 없어도 한 챌린지가 있으면 그것만 보임. 처음 결과면 안 보임

import type { Challenge } from '../../api/challenges'
import { slots } from '../../challenges/progress'
import { doneChallenges, doneText } from '../../challenges/indexLink'
import { CHANGE_TITLE } from '../../records/riskTrend'
import ChangeList from '../common/ChangeList'
import { CHALLENGE_NOT_IN_INDEX_NOTE, COMPARE_FIRST_NOTE, COMPARE_TITLE, DISEASE_LABEL, DONE_CHALLENGES_TITLE } from '../../prediction/labels'
import type { CompareGroup } from '../../prediction/compare'
import '../pair/pair.css'
import './prediction.css'

interface Props {
  groups: CompareGroup[]
  isFirst: boolean
  challenges: Challenge[] // 진행 중인 내 챌린지 (8-9). 못 불러왔으면 빈 배열
}

export default function CompareCard({ groups, isFirst, challenges }: Props) {
  const done = isFirst ? [] : doneChallenges(challenges)
  if (groups.length === 0 && !isFirst && done.length === 0) return null
  const hasCompare = groups.length > 0 || isFirst
  return (
    <section className="pred-card" aria-labelledby="pred-compare-title">
      <h3 className="pred-card__name" id="pred-compare-title">
        {hasCompare ? COMPARE_TITLE : DONE_CHALLENGES_TITLE}
      </h3>
      {groups.length === 0 && isFirst && <p className="pred-compare__first">{COMPARE_FIRST_NOTE}</p>}
      {groups.map((group) => (
        <div className="pred-factors__group" key={group.disease}>
          <h4 className="pred-factors__disease">{DISEASE_LABEL[group.disease]}</h4>
          <p className="pred-compare__title">{CHANGE_TITLE[group.change]}</p>
          <ChangeList rows={group.changes} />
        </div>
      ))}
      {done.length > 0 && (
        <div className={hasCompare ? 'pred-done pred-done--below' : 'pred-done'}>
          {hasCompare && <h4 className="pred-done__title">{DONE_CHALLENGES_TITLE}</h4>}
          <ul className="pred-done__list">
            {done.map((challenge) => (
              <li key={challenge.id}>
                <span className="pred-done__text">
                  <strong>{challenge.title}</strong>
                  <span className="pred-card__sub">{doneText(challenge)}</span>
                </span>
                <span className="pair-slots" aria-hidden="true">
                  {slots(challenge.this_week.checked, challenge.this_week.target).map((isFilled, index) => (
                    <span key={index} className={isFilled ? 'pair-slot is-filled' : 'pair-slot'} />
                  ))}
                </span>
              </li>
            ))}
          </ul>
          <p className="pred-card__sub">{CHALLENGE_NOT_IN_INDEX_NOTE}</p>
        </div>
      )}
    </section>
  )
}
