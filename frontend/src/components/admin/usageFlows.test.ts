import { expect, it } from 'vitest'
import type { UsageSummary } from '../../api/admin'
import { usageFlows } from './usageFlows'

const count = (member_count: number, use_count = member_count) => ({ member_count, use_count })
const steps: UsageSummary['steps'] = {
  CHALLENGE_TAB_OPENED: count(4, 9),
  CHALLENGE_OPENED: count(3),
  CHALLENGE_HABIT_PICKED: count(2),
  CHALLENGE_CREATED: count(1),
  CHAT_OPENED: count(0),
  CHAT_ASKED: count(0),
  SURVEY_OPENED: count(4),
  SURVEY_COMPLETED: count(4),
}

it('비율은 첫 단계 사람 기준, 아무도 안 열었으면 0', () => {
  const [challenge, chat, survey] = usageFlows(steps)
  expect(challenge.steps.map((step) => step.percent)).toEqual([100, 75, 50, 25])
  expect(challenge.steps[0]).toMatchObject({ members: 4, uses: 9 })
  expect(chat.steps.map((step) => step.percent)).toEqual([0, 0])
  expect(survey.steps[1].percent).toBe(100)
})
