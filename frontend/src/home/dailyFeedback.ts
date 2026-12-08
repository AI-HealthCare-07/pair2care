// frontend/src/home/dailyFeedback.ts
// "오늘의 한 가지" 피드백(11-9) 화면용 순수 함수. 컴포넌트와 떼어 테스트하려고 따로 둠
import { FEEDBACK_REASONS } from '../api/recommendationFeedback'
import type { MyFeedback } from '../api/recommendations'

/** 더 고를 게 없는 상태인지. 별로예요는 이유까지 골라야 접음 (이유는 선택이라 안 고르면 펼친 채로) */
export const isFeedbackComplete = (feedback: MyFeedback | null): feedback is MyFeedback =>
  feedback !== null && (feedback.is_helpful || feedback.reason !== null)

/** 접힌 줄에 보일 "고른 내용" 문장 */
export function feedbackSummary(feedback: MyFeedback): string {
  if (feedback.is_helpful) return '"도움 돼요"로 알려 주셨어요. 고마워요.'
  const reason = FEEDBACK_REASONS.find((item) => item.value === feedback.reason)?.label
  return reason ? `"별로예요, ${reason}"로 알려 주셨어요. 고마워요.` : '"별로예요"로 알려 주셨어요. 고마워요.'
}
