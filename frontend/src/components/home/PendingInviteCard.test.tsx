import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'
import PendingInviteCard from './PendingInviteCard'

const render = (saved: string | null) => {
  vi.stubGlobal('window', { sessionStorage: { getItem: () => saved } })
  return renderToStaticMarkup(
    <MemoryRouter>
      <PendingInviteCard />
    </MemoryRouter>,
  )
}
afterEach(() => vi.unstubAllGlobals())

it('메일 초대로 가입했으면 초대 화면으로 가는 카드를 보임', () => {
  const html = render('/invite#t=abc')
  expect(html).toContain('짝꿍 초대가 와 있어요')
  expect(html).toContain('href="/invite#t=abc"')
})

it('받은 초대가 없으면 아무것도 안 보임', () => {
  expect(render(null)).toBe('')
})
