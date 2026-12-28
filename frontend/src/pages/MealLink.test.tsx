// 홈 "오늘 식단 기록하기" : 기록 탭 맨 위가 아니라 식단 카드로 내려감 (12/28 현지)
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { expect, it } from 'vitest'
import { AuthContext } from '../auth/authContext'
import { RECORD_CARD_ID } from '../records/recordView'
import HomePage from './HomePage'
import MealsPage from './MealsPage'

const render = (page: React.ReactNode) =>
  renderToStaticMarkup(
    <AuthContext.Provider value={{ state: { status: 'loading' }, reload: async () => undefined, clear: () => undefined }}>
      <MemoryRouter>{page}</MemoryRouter>
    </AuthContext.Provider>,
  )

it('홈 버튼은 식단 카드 위치까지 붙은 주소로 감', () => {
  expect(render(<HomePage />)).toContain(`href="/records/meals#${RECORD_CARD_ID}"`)
})

it('식단 화면에 내려갈 카드가 하나 있음', () => {
  expect(render(<MealsPage />).split(`id="${RECORD_CARD_ID}"`)).toHaveLength(2)
})
