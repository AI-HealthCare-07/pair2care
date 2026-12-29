import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { confirmPasswordReset, requestPasswordReset } from './auth'
import { setAccessToken } from './client'
import { changePassword } from './users'
import { PASSWORD_RULE } from '../auth/passwordRule'

describe('비밀번호 찾기, 변경 API', () => {
  const fetchMock = vi.fn<(url: string, init: RequestInit) => Promise<Response>>()
  beforeEach(() => {
    setAccessToken('t')
    fetchMock.mockReset().mockImplementation(async () => new Response(null, { status: 204 }))
    vi.stubGlobal('fetch', fetchMock)
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    setAccessToken(null)
  })
  const sent = () => {
    const [url, init] = fetchMock.mock.calls[0]
    return [init.method, url.replace(/^.*\/api\/v1/, ''), JSON.parse(String(init.body))]
  }

  it('번호 요청 (2-7)', async () => {
    await requestPasswordReset('a@b.co')
    expect(sent()).toEqual(['POST', '/auth/password-reset', { email: 'a@b.co' }])
  })

  it('번호 확인 (2-7)', async () => {
    await confirmPasswordReset('a@b.co', '012345', 'NewPair2care!')
    expect(sent()).toEqual(['POST', '/auth/password-reset/confirm', { email: 'a@b.co', code: '012345', new_password: 'NewPair2care!' }])
  })

  it('변경하면 새 토큰으로 이어 씀 (옛 토큰은 서버가 끊음)', async () => {
    fetchMock.mockImplementationOnce(async () => new Response(JSON.stringify({ access_token: 'new' }), { status: 200 }))
    await changePassword('old', 'NewPair2care!')
    await requestPasswordReset('a@b.co')
    expect(new Headers(fetchMock.mock.calls[1][1].headers).get('Authorization')).toBe('Bearer new')
  })

  it('변경 (2-5), 현재 비밀번호가 틀리면 403 문구를 그대로 던짐', async () => {
    fetchMock.mockImplementation(async () => new Response(JSON.stringify({ detail: '현재 비밀번호가 맞지 않아요.' }), { status: 403 }))
    await expect(changePassword('old', 'NewPair2care!')).rejects.toThrow('현재 비밀번호가 맞지 않아요.')
    expect(sent()).toEqual(['PATCH', '/users/me/password', { current_password: 'old', new_password: 'NewPair2care!' }])
  })
})

it('비밀번호 규칙은 서버(2-1)와 같음', () => {
  expect(PASSWORD_RULE.test('Pair2care!')).toBe(true)
  for (const bad of ['Pa2!', 'onlyletters', 'Pair2care', 'Pair 2care!', '비밀번호Pair2!']) expect(PASSWORD_RULE.test(bad)).toBe(false)
})
