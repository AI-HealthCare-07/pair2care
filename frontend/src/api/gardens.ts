// 내 정원, 물 주기와 펫, 짝꿍 정원(api.md 8-14), 비밀 열매(8-15). 숨긴 선물과 벌칙은 열린 뒤에만 서버가 보내 줌 (REQ-PAIR-003)
import { isChallengeDemo } from './challenges'
import { ApiError, apiFetch, toApiError } from './client'
import { readCrisisNotice, type CrisisNotice } from './crisisNotice'
import { postSpend } from './drops'

export interface MyGarden {
  balance: number // 물방울 잔액
  water: number // 물 준 횟수
  stage: number // 서버가 water로 계산
  pets: number[] // 산 펫 번호
  pet: number | null // 나무 옆에 둔 펫
  pet_names: Record<string, string> // 펫 번호 → 지은 이름. 안 지은 펫은 없음
}

const loadMock = () => import('./gardens.mock')

export async function readMyGarden(signal: AbortSignal): Promise<MyGarden> {
  if (isChallengeDemo) return (await loadMock()).demoGarden
  const response = await apiFetch('/garden/me', { signal })
  if (!response.ok) throw await toApiError(response)
  return (await response.json()) as MyGarden
}

export async function waterTree(): Promise<MyGarden> {
  if (isChallengeDemo) return (await loadMock()).waterDemo()
  return postSpend<MyGarden>('/garden/water')
}

export async function buyPet(pet: number): Promise<MyGarden> {
  if (isChallengeDemo) return (await loadMock()).buyDemoPet(pet)
  return postSpend<MyGarden>(`/garden/pets/${pet}`)
}

/** 산 펫을 나무 옆에 둠. null이면 뺌 */
export async function placePet(pet: number | null): Promise<MyGarden> {
  if (isChallengeDemo) return (await loadMock()).placeDemoPet(pet)
  const response = await apiFetch('/garden/me', { method: 'PUT', body: JSON.stringify({ pet }) })
  if (!response.ok) throw await toApiError(response)
  return (await response.json()) as MyGarden
}

/** 이름에 위기 표현이 있어 저장하지 않음. 화면은 109 안내를 같이 보임 (REQ-NFR-015) */
export class CrisisNameError extends ApiError {
  notice: CrisisNotice
  constructor(message: string, notice: CrisisNotice) {
    super(422, message, 'CRISIS_PET_NAME')
    this.notice = notice
  }
}

/** 산 펫 이름 짓기. 비우면 원래 이름으로 돌아감 */
export async function namePet(pet: number, name: string): Promise<MyGarden> {
  if (isChallengeDemo) return (await loadMock()).nameDemoPet(pet, name)
  const response = await apiFetch(`/garden/pets/${pet}/name`, { method: 'PUT', body: JSON.stringify({ name }) })
  if (!response.ok) {
    const notice = readCrisisNotice(await response.clone().json().catch(() => null))
    const problem = await toApiError(response)
    throw notice ? new CrisisNameError(problem.message, notice) : problem
  }
  return (await response.json()) as MyGarden
}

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
  pet_name: string | null // 나무 옆에 둔 펫의 지은 이름
  fruit: GardenFruit
}

const demoChoices: Partial<Record<FruitMode, number>> = {}
let demoFruit: GardenFruit = {
  mode: 'GIFT', is_mode_locked: false, my_choice: null, is_my_fruit_open: false, partner_choice: null, is_partner_fruit_open: false,
}

export async function listPartnerGardens(signal: AbortSignal): Promise<PartnerGarden[]> {
  if (isChallengeDemo) return [{ user_id: 7, nickname: '현영', stage: 3, pet: 9, pet_name: '감자', fruit: demoFruit }]
  const response = await apiFetch('/garden/partners', { signal })
  if (!response.ok) throw await toApiError(response)
  return ((await response.json()) as { items: PartnerGarden[] }).items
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
