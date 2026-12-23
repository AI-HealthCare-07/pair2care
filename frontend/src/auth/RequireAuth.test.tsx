import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { expect, it } from 'vitest'
import type { Me } from '../api/users'
import { AuthContext } from './authContext'
import RequireAuth from './RequireAuth'

const me: Me = {
  id: 1, email: 'demo@example.com', nickname: '데모', gender: 'MALE',
  birthday: '1980-01-01', region: null, has_health_profile: true, admin_role: null, created_at: '2026-11-25T00:00:00+09:00',
}

const open = (needsReconsent: boolean, hasProfile = true) =>
  renderToStaticMarkup(
    <AuthContext.Provider value={{ state: { status: 'authed', me: { ...me, has_health_profile: hasProfile }, needsReconsent }, reload: async () => undefined, clear: () => undefined }}>
      <MemoryRouter initialEntries={['/home']}>
        <Routes>
          <Route element={<RequireAuth />}>
            <Route path="/home" element={<p>홈 화면</p>} />
          </Route>
        </Routes>
      </MemoryRouter>
    </AuthContext.Provider>,
  )

it('약관이 바뀌었으면 가려던 화면 대신 재동의 화면, 선택 동의까지 모두 꺼진 채로', () => {
  const html = open(true)
  expect(html).toContain('약관이 바뀌었어요')
  expect(html).not.toContain('홈 화면')
  expect(html).not.toContain('checked=""')
  expect(html).toContain('계정 삭제 요청') // 동의하지 않는 사람은 마이에 못 가서 여기서 (#600 현영 의견)
})

it('설문 전인 사람도 재동의가 먼저', () => {
  expect(open(true, false)).toContain('약관이 바뀌었어요')
})

it('이미 동의했으면 가려던 화면', () => {
  expect(open(false)).toContain('홈 화면')
})
