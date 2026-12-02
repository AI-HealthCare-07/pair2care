import { useState } from 'react'

// shortcut: 데모까지는 브라우저 localStorage에만 저장함 (기기를 바꾸면 처음 10개로 돌아감). 서버 저장은 데모 뒤에 정함
const storagePrefix = 'pair2care-preview-rewards-v3'
const startingBalance = 10
const dayFormat = new Intl.DateTimeFormat('en-CA', {   // en-CA 형식이 YYYY-MM-DD라서 씀
  timeZone: 'Asia/Seoul', year: 'numeric', month: '2-digit', day: '2-digit',
})

type Wallet = {
  balance: number
  attendanceDays: string[]
}

const startingWallet: Wallet = { balance: startingBalance, attendanceDays: [] }
const fallbackWallets = new Map<string, Wallet>()   // localStorage를 못 쓸 때 사용자별로 메모리에만 둠

// 같은 브라우저에서 여러 계정으로 로그인해도 물방울이 섞이지 않게 키에 사용자 id를 붙임
function storageKey(userId: number) {
  return `${storagePrefix}:${userId}`
}

function parseWallet(stored: string | null): Wallet | undefined {
  if (!stored) return
  const wallet = JSON.parse(stored) as Wallet
  if (Number.isSafeInteger(wallet.balance) && wallet.balance >= 0 &&
    Array.isArray(wallet.attendanceDays)) return wallet
}

function readWallet(key: string): Wallet {
  try {
    const stored = parseWallet(window.localStorage.getItem(key))
    if (stored) return stored
  } catch {
    // 저장소를 못 쓰거나 값이 깨졌으면 아래 메모리 값으로 이어감
  }
  return fallbackWallets.get(key) ?? startingWallet
}

export function usePreviewRewards(userId: number) {
  const key = storageKey(userId)
  const [wallet, setWallet] = useState(() => readWallet(key))
  const today = dayFormat.format(new Date())

  function update(change: (current: Wallet) => Wallet) {
    const current = readWallet(key)
    const next = change(current)
    fallbackWallets.set(key, next)
    try {
      window.localStorage.setItem(key, JSON.stringify(next))
    } catch {
      // 저장이 안 돼도 이번 접속 동안은 메모리 값으로 씀
    }
    setWallet(next)
    return next !== current
  }

  return {
    balance: wallet.balance,
    checkedIn: wallet.attendanceDays.includes(today),
    checkIn: () => update((current) => {
      const day = dayFormat.format(new Date())
      return current.attendanceDays.includes(day) ? current : {
        ...current, balance: current.balance + 1, attendanceDays: [...current.attendanceDays, day],
      }
    }),
    spendDrop: () => update((current) => current.balance === 0 ? current : {
      ...current, balance: current.balance - 1,
    }),
  }
}
