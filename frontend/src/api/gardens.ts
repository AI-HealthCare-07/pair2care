// 내 정원 저장과 짝꿍 정원 (api.md 8-14). 짝꿍에게는 닉네임, 나무 단계, 펫만 보임 (REQ-PAIR-003)
import { isChallengeDemo } from './challenges'
import { apiFetch, toApiError } from './client'

export interface PartnerGarden {
  user_id: number
  nickname: string
  stage: number | null // 아직 정원을 키우지 않았으면 null
  pet: number | null
}

export async function listPartnerGardens(signal: AbortSignal): Promise<PartnerGarden[]> {
  if (isChallengeDemo) return [{ user_id: 7, nickname: '현영', stage: 3, pet: 9 }]
  const response = await apiFetch('/garden/partners', { signal })
  if (!response.ok) throw await toApiError(response)
  return ((await response.json()) as { items: PartnerGarden[] }).items
}

export async function saveMyGarden(stage: number, pet: number | null): Promise<void> {
  if (isChallengeDemo) return
  const response = await apiFetch('/garden/me', { method: 'PUT', body: JSON.stringify({ stage, pet }) })
  if (!response.ok) throw await toApiError(response)
}
