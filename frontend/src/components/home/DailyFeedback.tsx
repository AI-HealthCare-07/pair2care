// frontend/src/components/home/DailyFeedback.tsx
// "오늘의 한 가지" 아래 도움 돼요 / 별로예요 (11-9, REQ-NFR-019). 별로예요면 이유를 하나 고를 수 있음(선택)
// 별로예요는 내 추천에서만 그 안내를 뺌. 전체 가드레일에는 팀이 검토한 뒤에만 반영됨 (X ≠ 부적절)
// 다 고르면(도움 돼요, 또는 별로예요 + 이유) 칩을 접고 고른 내용 한 줄 + "바꾸기"만 남김 (12/8, 펼쳐 둔 칩이 할 일이 남은 것처럼 보여서)

import { useEffect, useRef, useState } from 'react'
import { ApiError } from '../../api/client'
import { FEEDBACK_REASONS, saveFeedback } from '../../api/recommendationFeedback'
import type { FeedbackReason, MyFeedback } from '../../api/recommendations'
import { DISLIKED_NEXT_TEXT, feedbackSummary, isFeedbackComplete } from '../../home/dailyFeedback'
import Chip from '../common/Chip'

interface Props {
  recommendationId: number
  initial: MyFeedback | null
}

export default function DailyFeedback({ recommendationId, initial }: Props) {
  const [feedback, setFeedback] = useState<MyFeedback | null>(initial)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [editing, setEditing] = useState(() => !isFeedbackComplete(initial))
  const rootRef = useRef<HTMLDivElement>(null)
  const firstRender = useRef(true)

  // 접고 펼 때 누른 칩, 버튼이 사라지므로 포커스를 새 자리(바꾸기, 또는 첫 칩)로 옮김 (키보드, 낭독기 사용자가 위치를 잃지 않게)
  useEffect(() => {
    if (firstRender.current) {
      firstRender.current = false
      return
    }
    rootRef.current?.querySelector<HTMLButtonElement>(editing ? '.home-feedback__row button' : '.home-feedback__edit')?.focus()
  }, [editing])

  async function send(next: MyFeedback) {
    setSaving(true)
    setError(null)
    try {
      const saved = await saveFeedback(recommendationId, next)
      setFeedback(saved)
      if (isFeedbackComplete(saved)) setEditing(false)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '저장하지 못했어요. 다시 눌러 주세요.')
    } finally {
      setSaving(false)
    }
  }

  const pickReason = (reason: FeedbackReason) => void send({ is_helpful: false, reason: feedback?.reason === reason ? null : reason })
  const collapsed = isFeedbackComplete(feedback) && !editing
  const statusText = collapsed
    ? feedbackSummary(feedback)
    : feedback?.is_helpful === false
      ? `알려 줘서 고마워요. ${DISLIKED_NEXT_TEXT}`
      : '이 추천이 도움이 됐나요?'

  return (
    <div ref={rootRef} className={collapsed ? 'home-feedback home-feedback--done' : 'home-feedback'}>
      {!collapsed && (
        <>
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
        </>
      )}
      {/* 읽기 영역은 접힌 쪽, 펼친 쪽 모두 같은 요소를 두고 글만 바꿈 : 새로 생긴 영역은 낭독기가 못 읽을 수 있어서 */}
      <p className="home-muted" role="status">
        {statusText}
      </p>
      {collapsed && (
        <button type="button" className="home-feedback__edit" onClick={() => setEditing(true)}>
          바꾸기
        </button>
      )}
      {error && (
        <p className="ui-field__note is-error" role="alert">
          {error}
        </p>
      )}
    </div>
  )
}
