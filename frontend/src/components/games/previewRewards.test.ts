import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { usePreviewRewards } from './previewRewards'

vi.mock('react', () => ({
  useEffect: vi.fn(),
  useState: <Value,>(initialize: () => Value) => [initialize(), vi.fn()],
}))

describe('브라우저에 저장하는 하트와 레벨', () => {
  const walletKey = 'pair2care-preview-rewards-v3:42'
  const saved = new Map<string, string>()
  const setItem = vi.fn((key: string, value: string) => saved.set(key, value))

  beforeEach(() => {
    saved.clear()
    setItem.mockClear()
    vi.stubGlobal('window', {
      dispatchEvent: vi.fn(),
      localStorage: { getItem: (key: string) => saved.get(key) ?? null, setItem },
    })
  })

  afterEach(() => vi.unstubAllGlobals())

  it('저장이 막혀도 이번 접속 동안은 메모리 지갑으로 게임을 시작함', async () => {
    setItem.mockImplementation(() => { throw new Error('저장 막힘') })
    expect(await usePreviewRewards(44).takeHeart()).toBe(true)
    expect(usePreviewRewards(44).hearts).toBe(2)
    setItem.mockImplementation((key, value) => saved.set(key, value))
  })

  it('잠금 요청이 거부돼도 지갑을 씀', async () => {
    const request = vi.fn().mockRejectedValue(new Error('잠금 막힘'))
    vi.stubGlobal('window', { ...window, navigator: { locks: { request } } })
    expect(await usePreviewRewards(45).takeHeart()).toBe(true)
    expect(usePreviewRewards(45).hearts).toBe(2)
  })

  it('물방울이 있던 예전 지갑에서도 하트와 레벨을 이어서 씀', async () => {
    saved.set(walletKey, JSON.stringify({ balance: 7, attendanceDays: ['2026-12-22'], levels: { cats: 2 } }))
    expect(usePreviewRewards(42).gameLevel('cats')).toBe(2)
    expect(await usePreviewRewards(42).takeHeart()).toBe(true)
    expect(usePreviewRewards(42).hearts).toBe(2)
  })

  it('하트는 하루 3개이고, 낸 만큼 1개씩 채우되 3개를 넘지 않음', async () => {
    const rewards = usePreviewRewards(42)
    expect(rewards.hearts).toBe(3)
    expect(await rewards.refillHeart()).toBe(false)
    for (let count = 0; count < 3; count += 1) expect(await rewards.takeHeart()).toBe(true)
    expect(await rewards.takeHeart()).toBe(false)
    expect(await rewards.refillHeart()).toBe(true)
    expect(usePreviewRewards(42).hearts).toBe(1)
    expect(await rewards.refillHeart()).toBe(true) // 다른 탭에서 낸 것
    expect(usePreviewRewards(42).hearts).toBe(2)
  })

  it('성공하면 하트를 돌려주되 3개를 넘지 않음', async () => {
    const rewards = usePreviewRewards(42)
    await rewards.takeHeart()
    expect(usePreviewRewards(42).hearts).toBe(2)
    await rewards.returnHeart()
    expect(await rewards.returnHeart()).toBe(false)
    expect(usePreviewRewards(42).hearts).toBe(3)
  })

  it('날짜가 바뀌면 하트가 다시 3개', async () => {
    saved.set(walletKey, JSON.stringify({ hearts: { day: '2000-01-01', left: 0 } }))
    expect(usePreviewRewards(42).hearts).toBe(3)
  })

  it('게임마다 열린 가장 높은 레벨을 저장하고, 하트를 써도 남음', async () => {
    const rewards = usePreviewRewards(42)
    expect(rewards.gameLevel('sudoku')).toBe(1)
    await rewards.saveGameLevel('sudoku', 3)
    await rewards.saveGameLevel('sudoku', 1)
    await rewards.takeHeart()
    expect(usePreviewRewards(42).gameLevel('sudoku')).toBe(3)
    expect(usePreviewRewards(42).gameLevel('cats')).toBe(1)
    expect(usePreviewRewards(43).gameLevel('sudoku')).toBe(1)
  })

  it.each([0, 6, 2.5, '3', null])('저장된 레벨이 이상하면(%s) 1부터 시작하고, 새 레벨은 저장됨', async (level) => {
    saved.set(walletKey, JSON.stringify({ levels: { sudoku: level } }))
    expect(usePreviewRewards(42).gameLevel('sudoku')).toBe(1)
    await usePreviewRewards(42).saveGameLevel('sudoku', 3)
    expect(usePreviewRewards(42).gameLevel('sudoku')).toBe(3)
  })
})
