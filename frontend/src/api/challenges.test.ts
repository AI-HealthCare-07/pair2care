import { beforeEach, describe, expect, it, vi } from 'vitest'
import { continueSolo, declineChallenge, joinChallenge, leaveChallenge, listChallengeInvites, listChallenges, readChallenge } from './challenges'
import { apiFetch } from './client'

vi.mock('./client', async (importOriginal) => ({ ...(await importOriginal<typeof import('./client')>()), apiFetch: vi.fn() }))

const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

// 8-9 목록 한 줄 (가상 값)
const item = (id: number, myStatus: 'JOINED' | 'INVITED', extra: Record<string, unknown> = {}) => ({
  id,
  title: `챌린지 ${id}`,
  status: 'ACTIVE',
  my_status: myStatus,
  this_week: { checked: 0, target: 3 },
  checked_today: false,
  decision_required: false,
  mode: 'PAIR',
  ...extra,
})

// 8-9 상세 (가상 값). participants 중 is_me가 나
const detail = (myStatus: string, extra: Record<string, unknown> = {}) => ({
  id: 7,
  title: '물 6잔 마시기',
  status: 'ACTIVE',
  times_per_week: 5,
  mode: 'PAIR',
  starts_on: '2026-12-03',
  ends_on: null,
  participants: [
    { is_me: true, status: myStatus, times_per_week: 5, nickname: '나' },
    { is_me: false, status: 'JOINED', times_per_week: 5, nickname: '걷기 짝꿍' },
  ],
  my_checks: [],
  decision_required: false,
  ...extra,
})

beforeEach(() => vi.mocked(apiFetch).mockReset())

describe('8-9 목록 : 진행 중과 초대받은 챌린지 나누기 (짝꿍 챌린지 켜기, 12/17)', () => {
  it('진행 중 목록은 JOINED만, 초대 목록은 INVITED만', async () => {
    const items = [item(1, 'JOINED'), item(2, 'INVITED'), item(3, 'INVITED', { status: 'ENDED' })]
    vi.mocked(apiFetch).mockImplementation(async () => json(200, { items }))
    expect((await listChallenges(new AbortController().signal)).map((c) => c.id)).toEqual([1])
    expect((await listChallengeInvites(new AbortController().signal)).map((c) => c.id)).toEqual([2]) // 끝난 챌린지 초대는 빼고
  })
})

describe('8-8 초대 수락, 거절, 혼자 계속', () => {
  it('수락은 POST /join 뒤 상세로, 내가 JOINED라 체크할 수 있음', async () => {
    vi.mocked(apiFetch).mockResolvedValueOnce(json(200, detail('JOINED')))
    const joined = await joinChallenge(7)
    expect(vi.mocked(apiFetch).mock.calls[0]).toEqual(['/challenges/7/join', { method: 'POST' }])
    expect(joined.canCheck).toBe(true)
    expect(joined.partners).toEqual(['걷기 짝꿍'])
  })

  it('나가기는 POST /leave, 새 호스트를 골랐을 때만 본문을 보냄', async () => {
    vi.mocked(apiFetch).mockImplementation(async () => new Response(null, { status: 204 }))
    await leaveChallenge(7)
    await leaveChallenge(7, 9)
    expect(vi.mocked(apiFetch).mock.calls).toEqual([
      ['/challenges/7/leave', { method: 'POST' }],
      ['/challenges/7/leave', { method: 'POST', body: '{"new_owner_user_id":9}' }],
    ])
  })

  it('거절은 POST /decline 204', async () => {
    vi.mocked(apiFetch).mockResolvedValueOnce(new Response(null, { status: 204 }))
    await declineChallenge(7)
    expect(vi.mocked(apiFetch).mock.calls[0]).toEqual(['/challenges/7/decline', { method: 'POST' }])
  })

  it('혼자 계속은 POST /continue-solo 뒤 상세로, 고르기가 끝나서 다시 체크할 수 있음', async () => {
    vi.mocked(apiFetch).mockResolvedValueOnce(json(200, detail('JOINED', { mode: 'SOLO', decision_required: false })))
    const solo = await continueSolo(7)
    expect(vi.mocked(apiFetch).mock.calls[0]).toEqual(['/challenges/7/continue-solo', { method: 'POST' }])
    expect(solo.decisionRequired).toBe(false)
    expect(solo.canCheck).toBe(true)
  })

  it('서버 오류 문구를 그대로 올림 (짝꿍 관계가 끝나 수락 못 함 409)', async () => {
    vi.mocked(apiFetch).mockResolvedValueOnce(json(409, { detail: '짝꿍 관계가 끝나서 참여할 수 없어요.' }))
    await expect(joinChallenge(7)).rejects.toThrow('짝꿍 관계가 끝나서 참여할 수 없어요.')
  })
})

describe('8-9 상세 : 초대받은 챌린지와 고르는 중인 챌린지', () => {
  it('초대받은(INVITED) 챌린지는 체크할 수 없고 myStatus로 알 수 있음', async () => {
    vi.mocked(apiFetch).mockResolvedValueOnce(json(200, detail('INVITED')))
    const invited = await readChallenge(7, new AbortController().signal)
    expect(invited.myStatus).toBe('INVITED')
    expect(invited.canCheck).toBe(false)
  })

  it('고르는 중(decision_required)이면 체크 버튼을 숨김 (서버도 409)', async () => {
    vi.mocked(apiFetch).mockResolvedValueOnce(json(200, detail('JOINED', { decision_required: true })))
    const deciding = await readChallenge(7, new AbortController().signal)
    expect(deciding.decisionRequired).toBe(true)
    expect(deciding.canCheck).toBe(false)
    expect(deciding.canUndo).toBe(true) // 이미 한 체크 취소는 서버가 받음 (8-8, #514 CodeRabbit)
  })

  it('초대받은(INVITED) 챌린지는 취소할 체크도 없음', async () => {
    vi.mocked(apiFetch).mockResolvedValueOnce(json(200, detail('INVITED')))
    expect((await readChallenge(7, new AbortController().signal)).canUndo).toBe(false)
  })
})
