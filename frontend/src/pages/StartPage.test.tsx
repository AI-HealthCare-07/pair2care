// 시작 화면 : 가입 전에도 개인정보 처리방침을 볼 수 있음 (12/29)
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { expect, it } from 'vitest'
import { PRIVACY_POLICY_PATH } from '../auth/termsRoute'
import StartPage from './StartPage'

it('개인정보 처리방침 링크가 있음', () => {
  const html = renderToStaticMarkup(
    <MemoryRouter>
      <StartPage />
    </MemoryRouter>,
  )
  expect(html).toContain(`href="${PRIVACY_POLICY_PATH}"`)
  expect(html).toContain('>개인정보 처리방침</a>')
})
