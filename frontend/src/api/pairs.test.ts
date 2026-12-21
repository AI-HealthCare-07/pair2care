import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError, apiFetch } from './client'
import { acceptInvite, createEmailInvite, isFinalAcceptError, isPairStatusChanged, readInvite } from './pairs'

vi.mock('./client', async (importOriginal) => ({ ...(await importOriginal<typeof import('./client')>()), apiFetch: vi.fn() }))

beforeEach(() => vi.mocked(apiFetch).mockReset().mockImplementation(async () => new Response('{}', { status: 200 })))

describe('이메일 초대 요청 (8-2, 8-3b, 8-4b)', () => {
  const signal = new AbortController().signal
  const call = () => vi.mocked(apiFetch).mock.calls[0]

  it('초대 만들기는 이메일을 본문으로 보냄', async () => {
    await createEmailInvite('friend@example.com')
    expect(call()).toEqual(['/pairs/invites', { method: 'POST', body: '{"email":"friend@example.com"}' }])
  })

  it('메일 토큰은 주소가 아니라 본문으로 보냄', async () => {
    await readInvite({ token: 'Q2w' }, signal)
    expect(call()).toEqual(['/pairs/invites/preview', { method: 'POST', body: '{"token":"Q2w"}', signal }])
    vi.mocked(apiFetch).mockClear()
    await acceptInvite({ token: 'Q2w' })
    expect(call()).toEqual(['/pairs/invites/accept', { method: 'POST', body: '{"token":"Q2w"}' }])
  })

  it('공유 링크 코드는 지금처럼 주소로 보냄', async () => {
    await readInvite({ code: 'Xk3' }, signal)
    expect(call()).toEqual(['/pairs/invites/Xk3', { signal }])
    vi.mocked(apiFetch).mockClear()
    await acceptInvite({ code: 'Xk3' })
    expect(call()).toEqual(['/pairs/invites/Xk3/accept', { method: 'POST' }])
  })
})

describe('isFinalAcceptError (수락 연타 막기)', () => {
  it('다시 눌러도 같은 실패면 true : 내 초대 400, 없음 404, 이미 사용 409, 만료 410', () => {
    for (const status of [400, 404, 409, 410]) expect(isFinalAcceptError(new ApiError(status, 'x'))).toBe(true)
  })

  it('네트워크, 레이트 리미트 429, 서버 오류는 다시 누를 수 있게 false', () => {
    for (const status of [0, 429, 500, 502]) expect(isFinalAcceptError(new ApiError(status, 'x'))).toBe(false)
    expect(isFinalAcceptError(new Error('x'))).toBe(false)
  })
})

describe('isPairStatusChanged (8-6 409, #306)', () => {
  it('PAIR_STATUS_CHANGED code일 때만 true', () => {
    expect(isPairStatusChanged(new ApiError(409, 'x', 'PAIR_STATUS_CHANGED'))).toBe(true)
    expect(isPairStatusChanged(new ApiError(409, 'x'))).toBe(false)
    expect(isPairStatusChanged(new ApiError(404, 'x'))).toBe(false)
    expect(isPairStatusChanged(new Error('x'))).toBe(false)
  })
})
