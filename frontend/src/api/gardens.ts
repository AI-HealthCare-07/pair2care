// 내 정원 저장, 짝꿍 정원(api.md 8-14), 비밀 열매(8-15). 숨긴 선물과 벌칙은 열린 뒤에만 서버가 보내 줌 (REQ-PAIR-003)
import { isChallengeDemo } from './challenges'
import { apiFetch, toApiError } from './client'

export type FruitMode = 'GIFT' | 'PENALTY'

export interface GardenFruit {
  mode: FruitMode // 둘이 같이 씀
  is_mode_locked: boolean
  my_choice: number | null // 내가 숨긴 것
  is_my_fruit_open: boolean // 내가 숨긴 것이 짝꿍에게 열렸는지
  partner_choice: number | null // 짝꿍이 숨긴 것. 열리기 전에는 늘 null
  is_partner_fruit_open: boolean
}

export interface PartnerGarden {
  user_id: number
  nickname: string
  stage: number | null // 아직 정원을 키우지 않았으면 null
  pet: number | null
  fruit: GardenFruit
}

const demoChoices: Partial<Record<FruitMode, number>> = {}
let demoFruit: GardenFruit = {
  mode: 'GIFT', is_mode_locked: false, my_choice: null, is_my_fruit_open: false, partner_choice: null, is_partner_fruit_open: false,
}

export async function listPartnerGardens(signal: AbortSignal): Promise<PartnerGarden[]> {
  if (isChallengeDemo) return [{ user_id: 7, nickname: '현영', stage: 3, pet: 9, fruit: demoFruit }]
  const response = await apiFetch('/garden/partners', { signal })
  if (!response.ok) throw await toApiError(response)
  return ((await response.json()) as { items: PartnerGarden[] }).items
}

export async function saveMyGarden(stage: number, pet: number | null): Promise<void> {
  if (isChallengeDemo) return
  const response = await apiFetch('/garden/me', { method: 'PUT', body: JSON.stringify({ stage, pet }) })
  if (!response.ok) throw await toApiError(response)
}

/** choice를 빼면 방식만 바꿈 */
export async function saveGardenFruit(partnerId: number, mode: FruitMode, choice?: number): Promise<GardenFruit> {
  if (isChallengeDemo) {
    if (choice !== undefined) demoChoices[mode] = choice
    demoFruit = { ...demoFruit, mode, my_choice: demoChoices[mode] ?? null }
    return demoFruit
  }
  const response = await apiFetch(`/garden/partners/${partnerId}/fruit`, { method: 'PUT', body: JSON.stringify({ mode, choice }) })
  if (!response.ok) throw await toApiError(response)
  return (await response.json()) as GardenFruit
}
