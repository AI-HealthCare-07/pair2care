// 약관 전문 화면 : 처리방침과 약관이 각자 주소로 열림 (12/29)
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { expect, it } from 'vitest'
import { PRIVACY_POLICY_PATH, termsPath } from '../auth/termsRoute'
import TermsPage from './TermsPage'

const render = (path: string) =>
  renderToStaticMarkup(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/terms/:kind" element={<TermsPage />} />
      </Routes>
    </MemoryRouter>,
  )

it('처리방침 주소는 처리방침을 보여 줌', () => {
  const html = render(PRIVACY_POLICY_PATH)
  expect(html).toContain('<h1 class="ui-topbar__title">개인정보 처리방침</h1>')
  expect(html).toContain('15. 개인정보 보호 담당')
})

it('개인정보 동의 주소는 그대로 동의 글을 보여 줌', () => {
  expect(render(termsPath('PRIVACY'))).toContain('<h1 class="ui-topbar__title">개인정보 수집 및 이용 동의</h1>')
})
