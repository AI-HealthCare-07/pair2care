import { readGameLevels, saveGameLevel } from '../../api/gameLevels'

const waitMs = 3000   // 서버가 느려도 이만큼만 기다리고 브라우저에 저장된 레벨로 시작함

/** 브라우저와 서버 중 높은 레벨로 맞춤. 서버에 못 보냈던 레벨은 여기서 다시 보냄 */
export async function syncGameLevels(
  gameIds: readonly string[],
  localLevel: (gameId: string) => number,
  saveLocal: (gameId: string, level: number) => Promise<unknown>,
): Promise<void> {
  try {
    const levels = await readGameLevels(AbortSignal.timeout(waitMs))
    await Promise.all(gameIds.map((id) => {
      const saved = levels[id] ?? 1
      const local = localLevel(id)
      if (saved > local) return saveLocal(id, saved)
      if (local > saved) sendGameLevel(id, local)
    }))
  } catch {
    // 서버에 못 닿으면 브라우저 레벨로 하고, 다음에 들어올 때 다시 맞춤
  }
}

/** 게임을 멈추지 않게 기다리지 않음. 실패하면 다음에 들어올 때 다시 보냄 */
export function sendGameLevel(gameId: string, level: number): void {
  void saveGameLevel(gameId, level).catch(() => {})
}
