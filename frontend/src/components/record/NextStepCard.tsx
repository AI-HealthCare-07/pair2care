// frontend/src/components/record/NextStepCard.tsx
// "그래서, 이번 주는 이것 하나" 칸 (12/26). 최근 설문(3-2)에서 해당하는 습관을 5-4로 미리 계산해 예상이 가장 많이 낮아지는 것 하나만
//  - 권할 것이 없거나 못 불러오면 숨김. 숫자 없이 막대로만 (화면엔 점수를 안 씀)
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import type { Disease } from '../../api/predictions'
import { INDEX_NAME_BY_DISEASE } from '../../prediction/labels'
import { isBarelyChanged } from '../../records/dashboardStory'
import { loadNextStep, type LoadedStep } from '../../records/loadNextStep'
import { barPercent } from '../../records/riskTrend'

export default function NextStepCard({ disease }: { disease: Disease }) {
  const [step, setStep] = useState<LoadedStep | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    loadNextStep(disease, controller.signal)
      .then((next) => {
        if (!controller.signal.aborted) setStep(next)
      })
      .catch(() => {
        // 미리 보기 칸이라 못 불러오면 숨김
      })
    return () => controller.abort()
  }, [disease])

  if (!step) return null
  const { before, after } = step.result
  const indexName = INDEX_NAME_BY_DISEASE[disease]
  const barelyChanged = isBarelyChanged(disease, step.category)
  return (
    <section className="record-card next-step" aria-labelledby="next-step-title">
      <div>
        <h2 id="next-step-title" className="record-card__title">
          <span className="story-step">그래서, 이번 주는 이것 하나</span>
          {step.title}
        </h2>
        <p className="next-step__detail">{step.detail}</p>
      </div>
      {/* 막대는 너비로만 보여서 화면 읽기에는 문장으로 */}
      {!barelyChanged && <p className="ui-visually-hidden">바꾸면 {indexName}가 지금보다 낮을 것으로 예상돼요.</p>}
      <dl className="next-step__bars" aria-hidden="true">
        <div>
          <dt>지금</dt>
          <dd><span className="next-step__track"><span className="next-step__bar" style={{ width: `${barPercent(before.score)}%` }} /></span></dd>
        </div>
        <div>
          <dt>바꾸면 예상</dt>
          <dd><span className="next-step__track"><span className="next-step__bar is-after" style={{ width: `${barPercent(after.score)}%` }} /></span></dd>
        </div>
      </dl>
      {barelyChanged && <p className="next-step__detail">{indexName}엔 변화가 거의 없어요.</p>}
      <p className="record-muted next-step__note">
        막대는 {indexName}예요. 비슷한 조건의 사람들 기준 예상이라 사람마다 다를 수 있어요.
      </p>
      <Link className="ui-btn ui-btn--primary ui-btn--full" to={step.to}>
        {step.isDoing ? '하고 있는 챌린지 보기' : '챌린지로 시작하기'}
      </Link>
    </section>
  )
}
