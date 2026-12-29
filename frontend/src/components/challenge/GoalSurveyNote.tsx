// frontend/src/components/challenge/GoalSurveyNote.tsx
// 이번 주 목표를 채웠을 때 화면 안에 보이는 안내 (S-13 목록, S-15 상세). 챌린지 → 이번 주 설문 → 관리 지수로 이어지는 길
//  - 이번 주 설문을 이미 했으면 버튼 없이 안내만, 했는지 못 불러왔으면(7-3) 목표를 채웠다는 말만
//  - 부르는 쪽에서 목표를 채웠을 때만 그림
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { getDashboardSummary } from '../../api/dashboard'
import { SURVEY_DONE_NOTE, SURVEY_OFFER } from '../../challenges/indexLink'
import { WEEKLY_SURVEY_PATH } from '../../weekly/paths'
import './challenge.css'

export default function GoalSurveyNote({ title }: { title: string }) {
  const [isSurveyDone, setIsSurveyDone] = useState<boolean | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    getDashboardSummary(controller.signal).then(
      (summary) => {
        if (!controller.signal.aborted) setIsSurveyDone(summary.weekly_survey_done)
      },
      () => undefined,
    )
    return () => controller.abort()
  }, [])

  return <GoalSurveyNoteView title={title} isSurveyDone={isSurveyDone} />
}

export function GoalSurveyNoteView({ title, isSurveyDone }: { title: string; isSurveyDone: boolean | null }) {
  return (
    <div className="challenge-goal" role="status">
      <p>
        <strong>{title}</strong>
      </p>
      {isSurveyDone !== null && <p>{isSurveyDone ? SURVEY_DONE_NOTE : SURVEY_OFFER}</p>}
      {isSurveyDone === false && (
        <Link className="ui-btn ui-btn--primary ui-btn--full" to={WEEKLY_SURVEY_PATH}>
          이번 주 설문 하기
        </Link>
      )}
    </div>
  )
}
