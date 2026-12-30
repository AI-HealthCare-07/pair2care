import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, expect, it, vi } from 'vitest'
import { AuthContext } from '../auth/authContext'
import { useIsWide } from '../layouts/useIsWide'
import HomePage from './HomePage'

vi.mock('../layouts/useIsWide', () => ({ useIsWide: vi.fn(() => false) }))
beforeEach(() => vi.mocked(useIsWide).mockReset())

const render = (isWide: boolean) => {
  vi.mocked(useIsWide).mockReturnValue(isWide)
  return renderToStaticMarkup(
    <AuthContext.Provider value={{ state: { status: 'loading' }, reload: async () => undefined, clear: () => undefined }}>
      <MemoryRouter><HomePage /></MemoryRouter>
    </AuthContext.Provider>,
  )
}
// 태그 순서와 상관없이 같은 내용이 다 있는지 : 두 줄로 묶는 틀(home-col)만 빼고 태그를 세어 비교
const parts = (html: string) => (html.match(/<[a-z][^>]*>/g) ?? []).filter((tag) => tag !== '<div class="home-col">').sort()

it('넓은 창에서 두 줄로 나눠도 폰에 있는 카드가 빠지거나 겹치지 않음', () => {
  expect(parts(render(true))).toEqual(parts(render(false)))
})

it('폰은 한 줄 그대로, 넓은 창에서만 두 줄', () => {
  expect(render(false)).not.toContain('home-col')
  expect(render(true).match(/class="home-col"/g)).toHaveLength(2)
})
