// frontend/src/components/record/WeeklySurveyCard.tsx
// 기록 탭 위 "이번 주 설문" 카드 = S-11 진입 (12/1 팀 결정, 재설문 알림은 P2)
//  - 7-3 weekly_survey_done (#213): 그 주(월~일, KST)에 가입 설문·주간 재설문을 했으면 "이번 주 설문 완료"
//  - 같은 주에 두 번 해도 서버는 막지 않음 → 완료면 버튼 대신 완료 문구만 (api.md 정할 것 5번)
//  - 못 불러오면 조용히 숨김 (보조 카드, ChallengeRateCard와 같게)

import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { getDashboardSummary } from '../../api/dashboard'
import { WEEKLY_SURVEY_PATH } from '../../weekly/paths'
import './record.css'

export default function WeeklySurveyCard() {
  const [done, setDone] = useState<boolean | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    getDashboardSummary(controller.signal)
      .then((summary) => setDone(summary.weekly_survey_done))
      .catch(() => {
        // 보조 카드라 실패하면 숨김
      })
    return () => controller.abort()
  }, [])

  if (done === null) return null
  return (
    <section className="record-card" aria-labelledby="weekly-survey-title">
      <div className="record-card__head">
        <h2 id="weekly-survey-title" className="record-card__title">
          이번 주 설문
        </h2>
        {done && <span className="weekly-survey__done">완료</span>}
      </div>
      {done ? (
        <p className="record-muted">이번 주 설문을 마쳤어요. 다음 주 월요일부터 다시 할 수 있어요.</p>
      ) : (
        <>
          <p className="record-muted">몸무게, 음주, 흡연이 달라졌는지 알려 주시면 위험도를 다시 계산해 드려요.</p>
          <Link className="ui-btn ui-btn--primary ui-btn--full" to={WEEKLY_SURVEY_PATH}>
            이번 주 설문하기
          </Link>
        </>
      )}
    </section>
  )
}
