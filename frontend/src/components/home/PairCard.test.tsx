import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { expect, it } from 'vitest'
import type { PairToday } from '../../api/pairToday'
import { PairCardView } from './PairCard'

const base: PairToday = {
  state: 'NO_PAIR',
  partner: null,
  challenge: null,
  i_checked_today: null,
  partner_checked_today: null,
  cheer_options: [],
  sent_cheer: null,
  received_cheer: null,
  is_received_yesterday: false,
}
const partner = { user_id: 7, nickname: '민수' }
const waiting = { id: 30, title: '10분 걷기', filled: null, total: null }
const together = (mine: boolean, theirs: boolean): PairToday => ({
  ...base,
  state: 'TOGETHER',
  partner,
  challenge: { id: 30, title: '10분 걷기', filled: 4, total: 6 },
  i_checked_today: mine,
  partner_checked_today: theirs,
  cheer_options: ['하나', '둘', '셋'],
})
const render = (today: PairToday | 'loading' | null, hasInvite = false) =>
  renderToStaticMarkup(
    <MemoryRouter>
      <PairCardView today={today} hasInvite={hasInvite} onSent={() => undefined} />
    </MemoryRouter>,
  )

it.each<[string, PairToday, string, string | null]>([
  ['초대받음', { ...base, state: 'INVITED', partner, challenge: waiting }, '민수님이 같이 하재요', 'href="/challenges/30"'],
  ['둘 다 오늘 함', together(true, true), '오늘 둘 다 해냈어요!', 'href="/challenges/30"'],
  ['짝꿍만 함', together(false, true), '민수님이 오늘 해냈어요', null],
  ['나만 함', together(true, false), '민수님과 같이 힘내 볼까요?', null],
  ['둘 다 전', together(false, false), '민수님과 같이 힘내 볼까요?', null],
  ['답 기다림', { ...base, state: 'WAITING', partner, challenge: waiting }, '민수님의 답을 기다리고 있어요', 'href="/challenges/30"'],
  ['함께하는 챌린지 없음', { ...base, state: 'NO_CHALLENGE', partner }, '민수님과 짝꿍이에요', 'href="/challenges/new?partner=7"'],
  ['짝꿍 없음', base, '같이 하면 꾸준히 하기 쉬워요', 'href="/pairs"'],
])('%s : 글과 버튼', (_, today, headline, href) => {
  const html = render(today)
  expect(html).toContain('오늘의 짝꿍')
  expect(html).toContain(headline)
  if (href) expect(html).toContain(href)
  else expect(html).not.toContain('<a ')
  expect(html.includes('응원 한마디')).toBe(today.state === 'TOGETHER')
})

it('함께하는 챌린지는 이번 주 칸까지, 수락 전에는 제목만', () => {
  expect(render(together(false, true))).toContain('이번 주 함께 4/6칸')
  expect(render({ ...base, state: 'WAITING', partner, challenge: waiting })).not.toContain('칸')
})

it('짝꿍 초대가 와 있으면 "짝꿍 없음" 카드는 숨기고, 다른 상황은 그대로 보임', () => {
  expect(render(base, true)).toBe('')
  expect(render(together(false, true), true)).toContain('오늘의 짝꿍')
})

it('불러오는 중엔 스켈레톤, 못 불러오면 숨김', () => {
  expect(render('loading')).toContain('ui-skeleton')
  expect(render(null)).toBe('')
})
