import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { gardenStageIndex, gardenStages } from './gardenRewards'
import { usePreviewRewards } from './previewRewards'

vi.mock('react', () => ({
  useEffect: vi.fn(),
  useState: <Value,>(initialize: () => Value) => [initialize(), vi.fn()],
}))

describe('미리보기 물방울 지갑', () => {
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

  it('정원 걷기 보상과 게임 비용이 같은 지갑에 반영됨', async () => {
    const rewards = usePreviewRewards(42)

    const action = { type: 'walk', week: rewards.garden.week, walks: 1 } as const
    expect(await rewards.spendDrop()).toBe(true)
    expect(await rewards.updateGarden(action)).toBe(true)
    expect(await rewards.updateGarden(action)).toBe(false)
    expect(await rewards.spendDrop(2)).toBe(true)
    expect(usePreviewRewards(42).balance).toBe(8)
    expect(usePreviewRewards(42).garden.walks).toBe(1)
    expect(usePreviewRewards(43).balance).toBe(10)
  })

  it('체크를 취소했다가 다시 해도 물방울을 또 주지 않음', async () => {
    const rewards = usePreviewRewards(42)
    const walk = (walks: number) => rewards.updateGarden({ type: 'walk', week: rewards.garden.week, walks })

    expect(await walk(2)).toBe(true)
    expect(await walk(1)).toBe(false)
    expect(await walk(2)).toBe(false)
    expect(usePreviewRewards(42).balance).toBe(12)
    expect(await rewards.updateGarden({ type: 'walk', week: '2000-01-03', walks: 3 })).toBe(false)
  })

  it('저장이 막혀도 이번 접속 동안은 메모리 지갑으로 게임을 시작함', async () => {
    setItem.mockImplementation(() => { throw new Error('저장 막힘') })
    expect(await usePreviewRewards(44).spendDrop()).toBe(true)
    expect(usePreviewRewards(44).balance).toBe(9)
    setItem.mockImplementation((key, value) => saved.set(key, value))
  })

  it('잠금 요청이 거부돼도 지갑을 씀', async () => {
    const request = vi.fn().mockRejectedValue(new Error('잠금 막힘'))
    vi.stubGlobal('window', { ...window, navigator: { locks: { request } } })
    expect(await usePreviewRewards(45).spendDrop()).toBe(true)
    expect(usePreviewRewards(45).balance).toBe(9)
  })

  it('처음 받는 물방울만으로는 나무가 다 자라지 않음', () => {
    expect(gardenStageIndex(usePreviewRewards(42).balance)).toBeLessThan(gardenStages.length - 1)
  })

  it('출석 기록이 남은 예전 지갑도 잔액을 이어서 씀', async () => {
    saved.set(walletKey, JSON.stringify({ balance: 7, attendanceDays: ['2026-12-22'] }))
    expect(await usePreviewRewards(42).spendDrop()).toBe(true)
    expect(usePreviewRewards(42).balance).toBe(6)
  })

  it('하트는 하루 3개이고, 다 쓰면 물방울 1개로 1개를 채움', async () => {
    const rewards = usePreviewRewards(42)
    expect(rewards.hearts).toBe(3)
    expect(await rewards.refillHeart()).toBe(false)
    for (let count = 0; count < 3; count += 1) expect(await rewards.takeHeart()).toBe(true)
    expect(await rewards.takeHeart()).toBe(false)
    expect(await rewards.refillHeart()).toBe(true)
    expect(usePreviewRewards(42).hearts).toBe(1)
    expect(usePreviewRewards(42).balance).toBe(9)
  })

  it('성공하면 하트를 돌려주되 3개를 넘지 않음', async () => {
    const rewards = usePreviewRewards(42)
    await rewards.takeHeart()
    expect(usePreviewRewards(42).hearts).toBe(2)
    await rewards.returnHeart()
    expect(await rewards.returnHeart()).toBe(false)
    expect(usePreviewRewards(42).hearts).toBe(3)
  })

  it('날짜가 바뀌면 하트가 다시 3개이고, 물방울이 없으면 못 채움', async () => {
    saved.set(walletKey, JSON.stringify({ balance: 0, hearts: { day: '2000-01-01', left: 0 } }))
    const rewards = usePreviewRewards(42)
    expect(rewards.hearts).toBe(3)
    for (let count = 0; count < 3; count += 1) await rewards.takeHeart()
    expect(await rewards.refillHeart()).toBe(false)
  })

  it('게임마다 열린 가장 높은 레벨을 저장하고, 물방울과 정원을 써도 남음', async () => {
    const rewards = usePreviewRewards(42)
    expect(rewards.gameLevel('sudoku')).toBe(1)
    await rewards.saveGameLevel('sudoku', 3)
    await rewards.saveGameLevel('sudoku', 1)
    await rewards.spendDrop()
    await rewards.updateGarden({ type: 'water' })
    expect(usePreviewRewards(42).gameLevel('sudoku')).toBe(3)
    expect(usePreviewRewards(42).gameLevel('cats')).toBe(1)
    expect(usePreviewRewards(43).gameLevel('sudoku')).toBe(1)
  })

  it.each([0, 6, 2.5, '3', null])('저장된 레벨이 이상하면(%s) 1부터 시작함', (level) => {
    saved.set(walletKey, JSON.stringify({ balance: 5, levels: { sudoku: level } }))
    expect(usePreviewRewards(42).gameLevel('sudoku')).toBe(1)
  })

  it('잔액 부족이나 잘못된 비용에서는 저장된 지갑을 유지함', async () => {
    const existing = JSON.stringify({ balance: 1 })
    saved.set(walletKey, existing)
    const rewards = usePreviewRewards(42)

    expect(await rewards.spendDrop(2)).toBe(false)
    expect(await rewards.spendDrop(0)).toBe(false)
    expect(setItem).not.toHaveBeenCalled()
    expect(saved.get(walletKey)).toBe(existing)
  })
})
