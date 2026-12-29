import { renderToStaticMarkup } from 'react-dom/server'
import { expect, it } from 'vitest'
import type { Cheers } from '../../api/pairToday'
import CheerBox, { CheerProblem } from './CheerBox'

const render = (cheers: Partial<Cheers>, nickname: string | null = '민수') =>
  renderToStaticMarkup(
    <CheerBox challengeId={30} nickname={nickname} cheers={{ cheer_options: [], sent_cheer: null, received_cheer: null, is_received_yesterday: false, ...cheers }} onSent={() => undefined} />,
  )

it('보내기 전 : 고를 말 3개와 직접 쓰기', () => {
  const html = render({ cheer_options: ['오늘도 해냈네요!', '꾸준함이 멋져요', '저도 곧 할게요'] })
  expect(html).toContain('민수님에게 응원 한마디')
  expect(html.match(/<button/g)).toHaveLength(4)
  expect(html).toContain('직접 쓰기')
})

it('보낸 뒤 : 버튼은 사라지고 보낸 말이 보임', () => {
  const html = render({ cheer_options: ['꾸준함이 멋져요'], sent_cheer: '멋져요' })
  expect(html).toContain('민수님에게 응원을 보냈어요')
  expect(html).toContain('멋져요')
  expect(html).not.toContain('<button')
})

it('받은 응원은 보낼 수 없는 때에도 보임 (짝꿍이 나가면 닉네임 없이)', () => {
  expect(render({ received_cheer: '고마워요' })).toContain('민수님의 응원')
  expect(render({ received_cheer: '고마워요' }, null)).toContain('짝꿍의 응원')
  expect(render({ received_cheer: '고마워요' })).not.toContain('<button')
})

it('보여 줄 것이 없으면 아무것도 안 보임', () => {
  expect(render({})).toBe('')
})

it('위기 표현이면 보내지 않았다는 문구와 전화 버튼을 보임', () => {
  const notice = { title: '혹시 마음이 힘드신가요?', message: '109에 전화해 보세요.', phone: '109' }
  const html = renderToStaticMarkup(<CheerProblem result={{ kind: 'crisis', message: '이 글은 짝꿍에게 보내지 않았어요.', notice }} />)
  expect(html).toContain('이 글은 짝꿍에게 보내지 않았어요.')
  expect(html).toContain('href="tel:109"')
})

it('어제 받은 응원은 오늘 온 것처럼 보이지 않게 구분 (#595 현지 리뷰)', () => {
  expect(render({ received_cheer: '고마워요', is_received_yesterday: true })).toContain('민수님이 어제 보낸 응원')
  expect(render({ received_cheer: '고마워요', is_received_yesterday: true }, null)).toContain('짝꿍이 어제 보낸 응원')
  expect(render({ received_cheer: '고마워요' })).not.toContain('어제')
})
