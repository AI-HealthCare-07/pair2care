import { beforeEach, expect, it, vi } from 'vitest'
import { getAuthGeneration } from '../../api/client'
import { saveMyGarden } from '../../api/gardens'
import { shareGarden } from './shareGarden'

vi.mock('../../api/client', () => ({ getAuthGeneration: vi.fn(() => 1) }))
vi.mock('../../api/gardens', () => ({ saveMyGarden: vi.fn() }))
const save = vi.mocked(saveMyGarden)

beforeEach(() => {
  save.mockReset()
  vi.mocked(getAuthGeneration).mockReturnValue(1)
})

it('앞선 저장이 끝난 뒤에 가장 최근 값만 이어서 보냄', async () => {
  let finishFirst = () => {}
  save.mockImplementationOnce(() => new Promise((resolve) => { finishFirst = resolve })).mockResolvedValue()
  const first = shareGarden(1, 1, null)
  void shareGarden(1, 1, 3)
  const last = shareGarden(1, 2, 3)
  expect(save).toHaveBeenCalledTimes(1)
  finishFirst()
  await first
  expect(await last).toBe(true) // 기다리던 화면에도 저장이 끝난 것을 알림
  expect(save.mock.calls).toEqual([[1, null], [2, 3]])
  expect(await shareGarden(1, 2, 3)).toBe(false)
  expect(save).toHaveBeenCalledTimes(2)
})

it('저장에 실패하면 알리고, 다시 부르면 같은 값을 또 보냄', async () => {
  save.mockRejectedValueOnce(new Error('끊김')).mockResolvedValue()
  await expect(shareGarden(2, 1, null)).rejects.toThrow('끊김')
  expect(save).toHaveBeenCalledTimes(1)
  expect(await shareGarden(2, 1, null)).toBe(true)
  expect(save).toHaveBeenCalledTimes(2)
})

it('보내는 사이 로그아웃하면 남은 값을 다른 계정으로 보내지 않음', async () => {
  let finishFirst = () => {}
  save.mockImplementationOnce(() => new Promise((resolve) => { finishFirst = resolve }))
  const first = shareGarden(3, 1, null)
  void shareGarden(3, 2, null)
  vi.mocked(getAuthGeneration).mockReturnValue(2)
  finishFirst()
  await first
  expect(save).toHaveBeenCalledTimes(1)
})

it('다시 로그인하면 전에 저장한 값과 같아도 보냄', async () => {
  save.mockResolvedValue()
  await shareGarden(4, 2, 3)
  vi.mocked(getAuthGeneration).mockReturnValue(2)
  expect(await shareGarden(4, 2, 3)).toBe(true)
  expect(save).toHaveBeenCalledTimes(2)
})
