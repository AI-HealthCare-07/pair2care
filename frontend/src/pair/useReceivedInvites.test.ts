import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { ApiError } from '../api/client'
import { claimInvite } from '../api/pairs'
import { inviteLinks, linkPendingInvite } from './useReceivedInvites'

vi.mock('../api/pairs', () => ({ claimInvite: vi.fn(), listReceivedInvites: vi.fn(), isPairEnabled: true }))

let saved: string | null
beforeEach(() => {
  vi.mocked(claimInvite).mockReset()
  vi.stubGlobal('window', { sessionStorage: { getItem: () => saved, removeItem: () => void (saved = null) } })
})
afterEach(() => vi.unstubAllGlobals())

it('메일 초대는 계정에 연결하고 탭에서 지움', async () => {
  saved = '/invite#t=abc'
  await linkPendingInvite()
  expect(claimInvite).toHaveBeenCalledWith('abc')
  expect(saved).toBeNull()
})

it('못 쓰는 초대(404)는 지우고, 잠깐 실패하면 남겨서 다음에 다시', async () => {
  saved = '/invite#t=abc'
  vi.mocked(claimInvite).mockRejectedValueOnce(new ApiError(500, '잠시 후'))
  await linkPendingInvite()
  expect(saved).toBe('/invite#t=abc')
  vi.mocked(claimInvite).mockRejectedValueOnce(new ApiError(404, '없음'))
  await linkPendingInvite()
  expect(saved).toBeNull()
})

it('공유 링크는 누구나 받을 수 있어서 연결하지 않고 탭에 둠', async () => {
  saved = '/invite/demo'
  await linkPendingInvite()
  expect(claimInvite).not.toHaveBeenCalled()
  expect(saved).toBe('/invite/demo')
})

it('연결된 초대는 보낸 사람 닉네임과 함께, 탭에만 있는 초대는 주소만', () => {
  const linked = [{ pair_id: 3, requester_nickname: '민준', status: 'PENDING' as const, expires_at: '' }]
  expect(inviteLinks(linked, '/invite/demo')).toEqual([
    { to: '/invite/demo', nickname: null },
    { to: '/invite/received/3', nickname: '민준' },
  ])
})
