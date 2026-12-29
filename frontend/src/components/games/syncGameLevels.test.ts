import { beforeEach, expect, it, vi } from 'vitest'
import { readGameLevels, saveGameLevel } from '../../api/gameLevels'
import { syncGameLevels } from './syncGameLevels'

vi.mock('../../api/gameLevels', () => ({ readGameLevels: vi.fn(), saveGameLevel: vi.fn() }))

const ids = ['cats', 'memory', 'sudoku']
const local: Record<string, number> = { cats: 1, memory: 4, sudoku: 2 }
const saveLocal = vi.fn(async () => true)

beforeEach(() => {
  vi.mocked(readGameLevels).mockReset()
  vi.mocked(saveGameLevel).mockReset().mockResolvedValue()
  saveLocal.mockClear()
})

it('서버가 높으면 가져오고, 브라우저가 높으면 보내고, 같으면 그대로 둠', async () => {
  vi.mocked(readGameLevels).mockResolvedValue({ cats: 3, sudoku: 2 })
  await syncGameLevels(ids, (id) => local[id], saveLocal)
  expect(saveLocal.mock.calls).toEqual([['cats', 3]])
  expect(vi.mocked(saveGameLevel).mock.calls).toEqual([['memory', 4]])
})

it('서버에 못 닿거나 저장에 실패해도 게임은 이어짐', async () => {
  vi.mocked(readGameLevels).mockRejectedValueOnce(new Error('offline'))
  await expect(syncGameLevels(ids, (id) => local[id], saveLocal)).resolves.toBeUndefined()
  expect(saveLocal).not.toHaveBeenCalled()
  vi.mocked(readGameLevels).mockResolvedValueOnce({})
  vi.mocked(saveGameLevel).mockRejectedValue(new Error('offline'))
  await expect(syncGameLevels(ids, (id) => local[id], saveLocal)).resolves.toBeUndefined()
})
