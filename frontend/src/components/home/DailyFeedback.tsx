// frontend/src/components/home/DailyFeedback.tsx
// "오늘의 한 가지" 아래 도움 돼요 / 별로예요 (11-9, REQ-NFR-019). 별로예요면 이유를 하나 고를 수 있음(선택)
// 이 값은 사용자 만족도라서, 팀이 검토한 뒤에만 가드레일에 반영됨 (X ≠ 부적절)
// 다 고르면(도움 돼요, 또는 별로예요 + 이유) 칩을 접고 고른 내용 한 줄 + "바꾸기"만 남김 (12/8, 펼쳐 둔 칩이 할 일이 남은 것처럼 보여서)

import { useState } from 'react'
import { ApiError } from '../../api/client'
import { FEEDBACK_REASONS, saveFeedback } from '../../api/recommendationFeedback'
import type { FeedbackReason, MyFeedback } from '../../api/recommendations'
import Chip from '../common/Chip'

/** 더 고를 게 없는 상태인지. 별로예요는 이유까지 골라야 접음 (이유는 선택이라 안 고르면 펼친 채로) */
const isComplete = (feedback: MyFeedback | null) => feedback !== null && (feedback.is_helpful || feedback.reason !== null)

function summaryOf(feedback: MyFeedback): string {
  if (feedback.is_helpful) return '"도움 돼요"로 알려 주셨어요.'
  const reason = FEEDBACK_REASONS.find((item) => item.value === feedback.reason)?.label
  return reason ? `"별로예요, ${reason}"로 알려 주셨어요.` : '"별로예요"로 알려 주셨어요.'
}

interface Props {
  recommendationId: number
  initial: MyFeedback | null
}

export default function DailyFeedback({ recommendationId, initial }: Props) {
  const [feedback, setFeedback] = useState<MyFeedback | null>(initial)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [editing, setEditing] = useState(() => !isComplete(initial))

  async function send(next: MyFeedback) {
    setSaving(true)
    setError(null)
    try {
      const saved = await saveFeedback(recommendationId, next)
      setFeedback(saved)
      if (isComplete(saved)) setEditing(false)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '저장하지 못했어요. 다시 눌러 주세요.')
    } finally {
      setSaving(false)
    }
  }

  const pickReason = (reason: FeedbackReason) => void send({ is_helpful: false, reason: feedback?.reason === reason ? null : reason })

  if (feedback && !editing)
    return (
      <div className="home-feedback home-feedback--done">
        <p className="home-muted" role="status">
          {summaryOf(feedback)} 고마워요.
        </p>
        <button type="button" className="home-feedback__edit" onClick={() => setEditing(true)}>
          바꾸기
        </button>
      </div>
    )

  return (
    <div className="home-feedback">
      <div className="home-feedback__row" role="group" aria-label="이 추천이 도움이 됐나요?">
        <Chip selected={feedback?.is_helpful === true} disabled={saving} onClick={() => void send({ is_helpful: true, reason: null })}>
          도움 돼요
        </Chip>
        <Chip
          selected={feedback?.is_helpful === false}
          disabled={saving}
          onClick={() => void send({ is_helpful: false, reason: feedback?.is_helpful === false ? feedback.reason : null })}
        >
          별로예요
        </Chip>
      </div>
      {feedback?.is_helpful === false && (
        <div className="home-feedback__reasons" role="radiogroup" aria-label="별로인 이유 (선택)">
          {FEEDBACK_REASONS.map((item) => (
            <Chip
              key={item.value}
              mode="radio"
              selected={feedback.reason === item.value}
              disabled={saving}
              onClick={() => pickReason(item.value)}
            >
              {item.label}
            </Chip>
          ))}
        </div>
      )}
      <p className="home-muted" role="status">
        {feedback ? '알려 줘서 고마워요. 더 나은 추천을 만드는 데 참고할게요.' : '이 추천이 도움이 됐나요?'}
      </p>
      {error && (
        <p className="ui-field__note is-error" role="alert">
          {error}
        </p>
      )}
    </div>
  )
}
