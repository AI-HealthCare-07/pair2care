// 기록 고치기 화면 : 목록이 넘긴 기록은 방문 기록(history)에 남으므로, 지금 로그인한 사람의 것일 때만 보여 줌
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { expect, it } from 'vitest'
import type { HealthLog } from '../api/healthLogs'
import type { Me } from '../api/users'
import { AuthContext } from '../auth/authContext'
import RecordFormPage from './RecordFormPage'

const me: Me = {
  id: 1, email: 'demo@example.com', nickname: '데모', gender: 'MALE',
  birthday: '1980-01-01', region: null, has_health_profile: true, admin_role: null, created_at: '2026-11-25T00:00:00+09:00',
}
const log: HealthLog = { id: 9, log_type: 'BLOOD_PRESSURE', value: 138, value2: 84, unit: 'mmHg', measured_at: '2026-12-26T07:40:35+09:00', memo: '아침 약 먹기 전' }

const open = (state: unknown) =>
  renderToStaticMarkup(
    <AuthContext.Provider value={{ state: { status: 'authed', me, needsReconsent: false }, reload: async () => undefined, clear: () => undefined }}>
      <MemoryRouter initialEntries={[{ pathname: '/records/blood-pressure/edit', state }]}>
        <Routes>
          <Route path="/records/:kind/edit" element={<RecordFormPage isEdit />} />
        </Routes>
      </MemoryRouter>
    </AuthContext.Provider>,
  )

it('내 기록이면 값과 메모가 채워진 화면', () => {
  const html = open({ log, userId: 1 })
  expect(html).toContain('value="138"')
  expect(html).toContain('아침 약 먹기 전')
})

it('같은 탭에서 앞 사람이 열어 둔 기록이면 보여 주지 않음 (#670 CodeRabbit)', () => {
  for (const state of [{ log, userId: 2 }, { log }, null]) expect(open(state)).toBe('')
})
