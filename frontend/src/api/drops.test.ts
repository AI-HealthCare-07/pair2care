import { beforeEach, expect, it, vi } from 'vitest'
import { apiFetch } from './client'
import { isGameSpendUnsure, postSpend, spendGameDrops } from './drops'

vi.mock('./challenges', () => ({ isChallengeDemo: false }))
vi.mock('./client', async (original) => ({ ...await original<typeof import('./client')>(), apiFetch: vi.fn() }))
const send = vi.mocked(apiFetch)
const answer = (status: number, body: unknown) => new Response(JSON.stringify(body), { status })
const sentIds = () => send.mock.calls.map(([, options]) => JSON.parse(options!.body as string).request_id as string)

beforeEach(() => { send.mockReset() })

it('누를 때마다 새 번호로 보냄', async () => {
  send.mockImplementation(async () => answer(200, { balance: 9 }))
  expect(await postSpend('/garden/water')).toEqual({ balance: 9 })
  await postSpend('/garden/water')
  const [first, second] = sentIds()
  expect(first).not.toBe(second)
})

it('응답이 끊기거나 서버 오류면 다음에 같은 번호로 보내고, 성공한 뒤에는 새 번호를 씀', async () => {
  send.mockRejectedValueOnce(new TypeError('끊김')).mockResolvedValueOnce(answer(502, {}))
  await expect(postSpend('/games/drops', { use: 'SKIP' })).rejects.toThrow('끊김')
  await expect(postSpend('/games/drops', { use: 'SKIP' })).rejects.toThrow()
  send.mockImplementation(async () => answer(200, { balance: 8 }))
  await postSpend('/games/drops', { use: 'HEART' }) // 다른 일은 번호를 같이 쓰지 않음
  await postSpend('/games/drops', { use: 'SKIP' })
  await postSpend('/games/drops', { use: 'SKIP' })
  const [lost, failed, heart, retried, next] = sentIds()
  expect(failed).toBe(lost)
  expect(retried).toBe(lost)
  expect(heart).not.toBe(lost)
  expect(next).not.toBe(lost)
})

it('물방울이 모자라 거절되면 서버 문구를 알리고 다음에 새 번호로 보냄', async () => {
  send.mockImplementation(async () => answer(409, { detail: '물방울이 모자라요.' }))
  await expect(postSpend('/garden/pets/1')).rejects.toThrow('물방울이 모자라요.')
  await expect(postSpend('/garden/pets/1')).rejects.toThrow()
  const [first, second] = sentIds()
  expect(first).not.toBe(second)
})

it('끊긴 건너뛰기는 같은 사람, 같은 게임, 같은 레벨에서만 이어 감', async () => {
  send.mockRejectedValueOnce(new TypeError('끊김'))
  await expect(spendGameDrops('SKIP', '1 cats 1')).rejects.toThrow('끊김')
  expect(isGameSpendUnsure('SKIP', '1 cats 1')).toBe(true)
  send.mockImplementation(async () => answer(200, { balance: 6 }))
  const others = ['1 sudoku 1', '1 cats 2', '2 cats 1']
  for (const item of others) {
    expect(isGameSpendUnsure('SKIP', item)).toBe(false)
    await spendGameDrops('SKIP', item)
  }
  await spendGameDrops('SKIP', '1 cats 1')
  expect(isGameSpendUnsure('SKIP', '1 cats 1')).toBe(false)
  const ids = sentIds()
  expect(ids.at(-1)).toBe(ids[0])
  expect(new Set(ids).size).toBe(others.length + 1)
})
