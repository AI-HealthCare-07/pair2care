import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { setAccessToken } from './client'
import { requestAccountDeletion } from './users'

describe('requestAccountDeletion (2-9)', () => {
  beforeEach(() => setAccessToken('t'))
  afterEach(() => {
    vi.unstubAllGlobals()
    setAccessToken(null)
  })

  it('요청 주소로 POST를 보냄', async () => {
    const fetchMock = vi.fn<(url: string, init: RequestInit) => Promise<Response>>(async () => new Response(null, { status: 204 }))
    vi.stubGlobal('fetch', fetchMock)
    await requestAccountDeletion()
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toMatch(/\/users\/me\/deletion-request$/)
    expect(init.method).toBe('POST')
  })

  it('메일을 못 보냈으면 서버 문구로 실패를 알림', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ detail: '요청을 보내지 못했어요.' }), { status: 503 })))
    await expect(requestAccountDeletion()).rejects.toThrow('요청을 보내지 못했어요.')
  })
})
