import { useEffect, useState } from 'react'
import { maxGameLevel } from './GameRound'

// shortcut: 하트와 레벨을 브라우저 localStorage에 둠. 레벨은 서버에도 저장하지만(syncGameLevels) 하트는 기기마다 따로라, 기기를 바꿔 더 하는 것을 막아야 하면 서버로 옮김
// 물방울과 정원은 서버에 있음 (api.md 8-14, 8-16). 옛 지갑에 남은 balance와 garden은 읽지 않음
const storagePrefix = 'pair2care-preview-rewards-v3'
export const dailyHearts = 3
const walletEvent = 'pair2care-wallet-change'
const dayFormat = new Intl.DateTimeFormat('en-CA', {   // en-CA 형식이 YYYY-MM-DD라서 씀
  timeZone: 'Asia/Seoul', year: 'numeric', month: '2-digit', day: '2-digit',
})
const dayMs = 24 * 60 * 60 * 1000
const seoulOffsetMs = 9 * 60 * 60 * 1000   // 한국은 서머타임이 없어 늘 UTC+9

type Wallet = {
  hearts?: { day: string; left: number }   // 날짜(한국 시간)가 바뀌면 다시 3개
  levels?: Record<string, number>   // 게임마다 열린 가장 높은 레벨
}

const startingWallet: Wallet = {}
const fallbackWallets = new Map<string, Wallet>()   // 저장에 실패한 값만 사용자별로 메모리에 둠 (있으면 저장된 값보다 먼저 읽음)

// 같은 브라우저에서 여러 계정으로 로그인해도 하트가 섞이지 않게 키에 사용자 id를 붙임
function storageKey(userId: number) {
  return `${storagePrefix}:${userId}`
}

function parseWallet(stored: string | null): Wallet | undefined {
  if (!stored) return
  const wallet: unknown = JSON.parse(stored)
  if (typeof wallet === 'object' && wallet) return wallet
}

function readWallet(key: string): Wallet {
  const unsaved = fallbackWallets.get(key)
  if (unsaved) return unsaved
  try {
    const stored = parseWallet(window.localStorage.getItem(key))
    if (stored) return stored
  } catch {
    // 저장소를 못 쓰거나 값이 깨졌으면 기본 지갑으로 시작함
  }
  return startingWallet
}

function heartsLeft(wallet: Wallet, day: string) {
  const { hearts } = wallet
  if (hearts?.day !== day || !Number.isInteger(hearts.left) || hearts.left < 0 || hearts.left > dailyHearts) return dailyHearts
  return hearts.left
}

function levelOf(wallet: Wallet, gameId: string) {
  const level = wallet.levels?.[gameId] ?? 1
  return Number.isInteger(level) && level >= 1 && level <= maxGameLevel ? level : 1
}

// 화면을 켜 둔 채 한국 시간 자정을 넘기거나, 다른 탭에 있다 돌아오면 오늘 날짜를 다시 계산함
function useSeoulToday() {
  const [today, setToday] = useState(() => dayFormat.format(new Date()))

  useEffect(() => {
    const refresh = () => setToday(dayFormat.format(new Date()))
    const untilMidnight = dayMs - (Date.now() + seoulOffsetMs) % dayMs
    const timer = window.setTimeout(refresh, untilMidnight + 1000)   // 경계에 딱 걸리지 않게 1초 여유
    document.addEventListener('visibilitychange', refresh)
    return () => {
      window.clearTimeout(timer)
      document.removeEventListener('visibilitychange', refresh)
    }
  }, [today])   // 날짜가 바뀌면 다음 자정 타이머를 다시 걺

  return today
}

export function usePreviewRewards(userId: number) {
  const key = storageKey(userId)
  const [wallet, setWallet] = useState(() => readWallet(key))
  const today = useSeoulToday()

  useEffect(() => {
    function refresh() { setWallet(readWallet(key)) }
    function onStorage(event: StorageEvent) {
      if (event.key === null || event.key === key) {
        refresh()
      }
    }
    refresh()
    window.addEventListener('storage', onStorage)
    window.addEventListener(walletEvent, refresh)
    return () => {
      window.removeEventListener('storage', onStorage)
      window.removeEventListener(walletEvent, refresh)
    }
  }, [key])

  async function update(change: (current: Wallet) => Wallet) {
    function save() {
      const current = readWallet(key)
      const next = change(current)
      if (next === current) {
        setWallet(current)
        return false
      }
      try {
        window.localStorage.setItem(key, JSON.stringify(next))
        fallbackWallets.delete(key)
      } catch {
        fallbackWallets.set(key, next)   // 저장이 안 되면 이번 접속 동안은 메모리 값을 먼저 읽음
      }
      setWallet(next)
      window.dispatchEvent(new Event(walletEvent))
      return true
    }
    const locks = window.navigator?.locks
    if (!locks) return save()
    let hasRun = false
    try {
      return await locks.request(key, () => {
        hasRun = true
        return save()
      })
    } catch (problem) {
      if (hasRun) throw problem
      return save()   // 저장소가 막힌 브라우저는 잠금 요청부터 거부해서, 잠금 없이 메모리 지갑으로 이어 감
    }
  }

  function updateHearts(change: (left: number) => number) {
    return update((current) => {
      const day = dayFormat.format(new Date())
      const left = heartsLeft(current, day)
      const next = change(left)
      return next === left ? current : { ...current, hearts: { day, left: next } }
    })
  }

  return {
    hearts: heartsLeft(wallet, today),
    /** 판을 시작할 때 하트 1개를 미리 빼고 성공하면 돌려줌. 하다가 나가거나 새로고침해도 실패로 남게 */
    takeHeart: () => updateHearts((left) => Math.max(left - 1, 0)),
    returnHeart: () => updateHearts((left) => Math.min(left + 1, dailyHearts)),
    /** 물방울을 쓴 뒤에 부름 (api.md 8-18). 두 탭에서 각각 냈으면 2개가 되게 1개씩 더함 */
    refillHeart: () => updateHearts((left) => Math.min(left + 1, dailyHearts)),
    /** 이어 할 레벨. 저장한 적 없거나 값이 이상하면 1 */
    gameLevel: (gameId: string) => levelOf(wallet, gameId),
    /** 낮은 레벨을 다시 해도 열린 레벨은 내려가지 않음 */
    saveGameLevel: (gameId: string, level: number) => update((current) =>
      level <= levelOf(current, gameId) ? current : { ...current, levels: { ...current.levels, [gameId]: level } },
    ),
  }
}
