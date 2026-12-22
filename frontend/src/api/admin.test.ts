import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { listManagers, listMembers } from './admin'
import { setAccessToken } from './client'

describe('회원 현황 API (14-7, 14-8, 14-10)', () => {
  const fetchMock = vi.fn<(url: string, init: RequestInit) => Promise<Response>>()
  beforeEach(() => {
    setAccessToken('t')
    fetchMock.mockReset().mockImplementation(async () => Response.json({ items: [], next_cursor: null }))
    vi.stubGlobal('fetch', fetchMock)
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    setAccessToken(null)
  })
  const sent = () => {
    const [url, init] = fetchMock.mock.calls[0]
    return { url: url.replace(/^.*\/api\/v1/, ''), method: init.method ?? 'GET', body: init.body }
  }

  it('검색어는 주소에 넣지 않고 본문으로 보냄', async () => {
    await listMembers({ kind: 'MEMBER', nickname: '걷기' }, 20)
    expect(sent()).toEqual({
      url: '/admin/members/search',
      method: 'POST',
      body: JSON.stringify({ kind: 'MEMBER', nickname: '걷기', cursor: 20 }),
    })
  })
  it('검색어가 없으면 목록 주소', async () => {
    await listMembers({ kind: 'MEMBER', joined_from: '2026-12-22' })
    expect(sent()).toMatchObject({ url: '/admin/members?kind=MEMBER&joined_from=2026-12-22', method: 'GET' })
  })
  it('관리자 역할 거르기', async () => {
    await listManagers('ADMIN')
    expect(sent().url).toBe('/admin/managers?role=ADMIN')
  })
})
