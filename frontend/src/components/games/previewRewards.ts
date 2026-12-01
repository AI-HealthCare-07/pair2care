import { useState } from 'react'

const storageKey = 'pair2care-preview-rewards-v2'
const previousStorageKey = 'pair2care-preview-rewards-v1'
const startingBalance = 10
const dayFormat = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Asia/Seoul', year: 'numeric', month: '2-digit', day: '2-digit',
})

type Wallet = {
  balance: number
  attendanceDays: string[]
}

const startingWallet: Wallet = { balance: startingBalance, attendanceDays: [] }
let fallbackWallet: Wallet | undefined

function parseWallet(stored: string | null): (Wallet & { challengeClaimed?: boolean }) | undefined {
  if (!stored) return
  const wallet = JSON.parse(stored) as Wallet & { challengeClaimed?: boolean }
  if (Number.isSafeInteger(wallet.balance) && wallet.balance >= 0 &&
    Array.isArray(wallet.attendanceDays)) return wallet
}

function readWallet(): Wallet {
  try {
    const current = parseWallet(window.localStorage.getItem(storageKey))
    if (current) return current
    const previous = parseWallet(window.localStorage.getItem(previousStorageKey))
    if (previous && !fallbackWallet) {
      fallbackWallet = {
        balance: startingBalance + previous.balance - Number(previous.challengeClaimed === true),
        attendanceDays: previous.attendanceDays,
      }
    }
  } catch {
    // The local preview can still run when file storage is unavailable.
  }
  return fallbackWallet ?? startingWallet
}

export function usePreviewRewards() {
  const [wallet, setWallet] = useState(readWallet)
  const today = dayFormat.format(new Date())

  function update(change: (current: Wallet) => Wallet) {
    const current = readWallet()
    const next = change(current)
    fallbackWallet = next
    try {
      window.localStorage.setItem(storageKey, JSON.stringify(next))
    } catch {
      // Keep the balance in memory for this preview session.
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
