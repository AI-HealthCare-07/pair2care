// 물방울 잔액 (api.md 8-16)과 쓰기 (8-14, 8-18)
import { isChallengeDemo } from './challenges'
import { ApiError, apiFetch, toApiError } from './client'

// 결과를 모르는 요청의 번호. 다시 누르면 같은 번호로 보내서 물방울이 두 번 빠지지 않게 함
// shortcut: 메모리에만 둠. 응답을 못 받은 채 새로고침하면 이미 빠졌는지 화면이 모름, 그런 문의가 생기면 저장해 둠
const unsure = new Map<string, string>()

/** 물방울을 쓰는 요청 하나. 응답이 끊기거나 서버 오류(5xx)면 다음에 같은 번호로 다시 보냄.
 * item : 주소와 본문이 같아도 다른 일이면 다르게 넣음 */
export async function postSpend<Result>(path: string, body: Record<string, string> = {}, item = ''): Promise<Result> {
  const key = path + JSON.stringify(body) + item
  const requestId = unsure.get(key) ?? crypto.randomUUID()
  unsure.set(key, requestId)
  const response = await apiFetch(path, { method: 'POST', body: JSON.stringify({ ...body, request_id: requestId }) })
  const result = response.ok ? await response.json() as Result : await toApiError(response)
  if (!(result instanceof ApiError)) {
    unsure.delete(key)
    return result
  }
  if (result.status < 500) unsure.delete(key)
  throw result
}

export async function readDropBalance(signal: AbortSignal): Promise<number> {
  if (isChallengeDemo) return (await import('./gardens.mock')).demoGarden.balance
  const response = await apiFetch('/drops?limit=1', { signal })
  if (!response.ok) throw await toApiError(response)
  return ((await response.json()) as { balance: number }).balance
}

export type GameDropUse = 'HEART' | 'SKIP'

const gameDropsPath = '/games/drops'

/** 결과를 모르는 요청이 남았는지. 이미 물방울이 빠졌을 수 있어 잔액이 모자라도 다시 누를 수 있어야 함 */
export function isGameSpendUnsure(use: GameDropUse, item: string): boolean {
  return unsure.has(gameDropsPath + JSON.stringify({ use }) + item)
}

/** 쓰고 난 잔액을 돌려줌. item : 누가 어느 게임 몇 레벨에 쓰는지 (서버로 보내지 않음) */
export async function spendGameDrops(use: GameDropUse, item: string): Promise<number> {
  if (isChallengeDemo) return (await import('./gardens.mock')).spendDemo(use === 'HEART' ? 1 : 2)
  return (await postSpend<{ balance: number }>(gameDropsPath, { use }, item)).balance
}
