import { describe, expect, it } from 'vitest'
import { feedbackSummary, isFeedbackComplete } from './dailyFeedback'

describe('isFeedbackComplete', () => {
  it('아직 안 골랐으면 펼침', () => expect(isFeedbackComplete(null)).toBe(false))
  it('도움 돼요는 바로 접음', () => expect(isFeedbackComplete({ is_helpful: true, reason: null })).toBe(true))
  it('별로예요 + 이유면 접음', () => expect(isFeedbackComplete({ is_helpful: false, reason: 'NOT_FIT' })).toBe(true))
  it('별로예요만 고르면 펼친 채로', () => expect(isFeedbackComplete({ is_helpful: false, reason: null })).toBe(false))
})

describe('feedbackSummary', () => {
  it('도움 돼요', () => expect(feedbackSummary({ is_helpful: true, reason: null })).toBe('"도움 돼요"로 알려 주셨어요. 고마워요.'))
  it('별로예요 + 이유는 이유 이름까지', () =>
    expect(feedbackSummary({ is_helpful: false, reason: 'NOT_FIT' })).toBe('"별로예요, 나한테 안 맞아요"로 알려 주셨어요. 앞으로는 다른 추천을 먼저 보여 드릴게요.'))
  it('별로예요만', () => expect(feedbackSummary({ is_helpful: false, reason: null })).toBe('"별로예요"로 알려 주셨어요. 앞으로는 다른 추천을 먼저 보여 드릴게요.'))
})
