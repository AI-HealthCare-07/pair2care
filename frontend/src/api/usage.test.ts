import { expect, it } from 'vitest'
import { hasPickedHabit, openedEvent } from './usage'

it('정해 둔 화면만 셈', () => {
  expect(openedEvent('/challenges')).toBe('CHALLENGE_TAB_OPENED')
  expect(openedEvent('/challenges/new')).toBe('CHALLENGE_OPENED')
  expect(openedEvent('/chat/')).toBe('CHAT_OPENED')
  expect(openedEvent('/onboarding')).toBe('SURVEY_OPENED')
  for (const path of ['/', '/home', '/challenges/3', '/records/bp', '/survey/edit']) expect(openedEvent(path)).toBeNull()
})

it('습관 고르기는 만들기 화면에서 template이 있을 때만', () => {
  expect(hasPickedHabit('/challenges/new', '?template=custom&partner=2')).toBe(true)
  expect(hasPickedHabit('/challenges/new', '?partner=2')).toBe(false)
  expect(hasPickedHabit('/chat', '?template=1')).toBe(false)
  expect(hasPickedHabit('/challenges', '?template=1')).toBe(false)
})
