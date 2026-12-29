// 미니게임에서 열린 레벨 (api.md 8-17). 같은 계정이면 어느 기기에서든 이어 함
import { isChallengeDemo } from './challenges'
import { apiFetch, toApiError } from './client'

export async function readGameLevels(signal: AbortSignal): Promise<Record<string, number>> {
  if (isChallengeDemo) return {}
  const response = await apiFetch('/games/levels', { signal })
  if (!response.ok) throw await toApiError(response)
  return ((await response.json()) as { levels: Record<string, number> }).levels
}

/** 서버는 저장된 값보다 높을 때만 바꿈 */
export async function saveGameLevel(game: string, level: number): Promise<void> {
  if (isChallengeDemo) return
  const response = await apiFetch(`/games/${game}/level`, { method: 'PUT', body: JSON.stringify({ level }) })
  if (!response.ok) throw await toApiError(response)
}
