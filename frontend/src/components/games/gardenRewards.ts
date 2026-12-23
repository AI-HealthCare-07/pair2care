export const gardenPets = [
  { name: '다람쥐', cost: 2 },
  { name: '고양이', cost: 3 },
  { name: '강아지', cost: 3 },
  { name: '새', cost: 2 },
  { name: '나비', cost: 2 },
  { name: '애벌레', cost: 1 },
  // 저장된 구매 번호가 순서라서 새 펫은 맨 뒤에만 더함
  { name: '회색 태비', cost: 3 },
  { name: '샴 고양이', cost: 3 },
  { name: '비숑', cost: 3 },
  { name: '웰시코기', cost: 3 },
] as const

export const gardenStages = [
  { name: '새싹', water: 0 },
  { name: '묘목', water: 2 },
  { name: '작은 나무', water: 4 },
  { name: '큰 나무', water: 7 },
  { name: '열매', water: 10 },
] as const

export function gardenStageIndex(water: number) {
  return gardenStages.reduce((current, entry, index) => water >= entry.water ? index : current, 0)
}

// 나무에 숨기는 비밀 열매. 벌칙은 가볍게 웃고 넘길 것만
export const gardenSecrets = {
  gift: ['영화 쏘기', '안마 10분', '소원 하나'],
  penalty: ['커피 사기', '설거지 하루', '웃긴 셀카 보내기'],
} as const

export type GardenSecret = {
  mode: keyof typeof gardenSecrets
  choice: number
  otherChoice?: number   // 다른 방식(선물이면 벌칙)에서 골라 둔 것
}

/** 선물과 벌칙을 오가도 각각 골라 둔 것을 기억함 */
export function switchSecret(secret: GardenSecret, mode: GardenSecret['mode']): GardenSecret {
  if (secret.mode === mode) return secret
  return { mode, choice: secret.otherChoice ?? 0, otherChoice: secret.choice }
}

export type Garden = {
  week: string
  walks: number   // 이번 주에 물방울을 이미 받은 걷기 횟수 (실제 횟수는 챌린지 API)
  water: number
  pets: number[]
  activePet: number | null
  secret?: GardenSecret
}

export type GardenAction =
  | { type: 'walk'; week: string; walks: number }
  | { type: 'water' }
  | { type: 'secret'; secret: GardenSecret }
  | { type: 'pet'; pet: number; isPurchase: boolean }

export function gardenForWeek(garden: Garden | undefined, week: string): Garden {
  if (!garden) return { week, walks: 0, water: 0, pets: [], activePet: null }
  return garden.week === week ? garden : { ...garden, week, walks: 0 }
}

export function applyGardenAction<Wallet extends { balance: number; garden?: Garden }>(
  wallet: Wallet, week: string, action: GardenAction,
): Wallet {
  const garden = gardenForWeek(wallet.garden, week)
  const balance = wallet.balance
  switch (action.type) {
    case 'walk':
      // 체크를 취소해도 받은 횟수는 그대로 둬서, 다시 체크해 물방울을 또 받지 못하게 함
      if (action.week !== week || action.walks <= garden.walks) return wallet
      return { ...wallet, balance: balance + action.walks - garden.walks, garden: { ...garden, walks: action.walks } }
    case 'water':
      if (balance < 1 || garden.water >= gardenStages[gardenStages.length - 1].water) return wallet
      return { ...wallet, balance: balance - 1, garden: { ...garden, water: garden.water + 1 } }
    case 'secret':
      return { ...wallet, garden: { ...garden, secret: action.secret } }
    case 'pet': {
      const pet = gardenPets[action.pet]
      if (!pet) return wallet
      const owned = garden.pets.includes(action.pet)
      if (action.isPurchase) {
        if (owned || balance < pet.cost) return wallet
        return { ...wallet, balance: balance - pet.cost, garden: { ...garden, pets: [...garden.pets, action.pet] } }
      }
      if (!owned) return wallet
      return { ...wallet, garden: { ...garden, activePet: garden.activePet === action.pet ? null : action.pet } }
    }
  }
}
