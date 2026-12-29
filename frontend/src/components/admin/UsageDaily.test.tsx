import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { expect, it } from 'vitest'
import type { UsageStep, UsageSummary } from '../../api/admin'
import { getAdminUsage } from '../../api/admin.mock'
import UsageDaily from './UsageDaily'
import { dayText, usageFlows } from './usageFlows'

const NONE = Object.fromEntries(
  ['CHALLENGE_TAB_OPENED', 'CHALLENGE_OPENED', 'CHALLENGE_HABIT_PICKED', 'CHALLENGE_CREATED', 'CHAT_OPENED', 'CHAT_ASKED', 'SURVEY_OPENED', 'SURVEY_COMPLETED'].map(
    (step) => [step as UsageStep, { member_count: 0, use_count: 0 }],
  ),
) as UsageSummary['steps']
const busy = { ...NONE, CHAT_OPENED: { member_count: 4, use_count: 9 }, CHAT_ASKED: { member_count: 1, use_count: 6 } }
const daily = [
  { date: '2026-12-23', steps: NONE },
  { date: '2026-12-24', steps: busy },
]
const [challenge, chat] = usageFlows(busy)
const render = (flow: typeof chat) => renderToStaticMarkup(createElement(UsageDaily, { flow, daily }))

it('단계마다 하루에 막대 하나, 높이는 첫 단계의 가장 많은 날 기준', () => {
  const html = render(chat)
  expect([...html.matchAll(/height:([\d.]+)%/g)].map((m) => m[1])).toEqual(['0', '100', '0', '25'])
  expect(html).toContain('title="12월 23일, 0명, 0번"')
})

it('표는 최근 날부터', () => {
  const rows = [...render(chat).matchAll(/<th scope="row">(.*?)<\/th>/g)].map((m) => m[1])
  expect(rows).toEqual(['12월 24일', '12월 23일'])
})

it('기간 내내 기록이 없는 흐름은 막대와 표 대신 안내', () => {
  const html = render(challenge)
  expect(html).toContain('아직 기록이 없어요')
  expect(html).not.toMatch(/height:|<table/)
})

it('날짜 글자, 가짜 데이터는 고른 기간만큼 오늘까지', async () => {
  expect(dayText('2026-01-05')).toBe('1월 5일')
  const usage = await getAdminUsage(30)
  expect(usage.daily).toHaveLength(30)
  expect(usage.since).toBe(usage.daily[0].date)
})
