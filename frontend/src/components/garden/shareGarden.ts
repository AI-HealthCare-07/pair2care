import { getAuthGeneration } from '../../api/client'
import { saveMyGarden } from '../../api/gardens'

type SharedGarden = { stage: number; pet: number | null; login: number }

const latest = new Map<number, SharedGarden>() // 짝꿍에게 보여 줄 가장 최근 값
const saved = new Map<number, string>() // 이번 접속에서 서버에 저장한 값. 화면을 옮겨 다녀도 같은 값을 또 보내지 않게
const sending = new Set<number>()

/** 한 번에 하나씩 보내서, 늦게 끝난 옛 저장이 최근 값을 덮어쓰지 않게 함. 새로 저장한 것이 있으면 true */
export async function shareGarden(userId: number, stage: number, pet: number | null): Promise<boolean> {
  latest.set(userId, { stage, pet, login: getAuthGeneration() })
  if (sending.has(userId)) return false
  sending.add(userId)
  let hasSaved = false
  for (;;) {
    const next = latest.get(userId)!
    const value = `${next.stage}:${next.pet}`
    // 보내는 사이 로그아웃했으면 멈춤 (다른 계정의 정원으로 저장되지 않게)
    if (saved.get(userId) === value || next.login !== getAuthGeneration()) break
    try {
      await saveMyGarden(next.stage, next.pet)
      saved.set(userId, value)
      hasSaved = true
    } catch {
      saved.delete(userId) // 서버에 어느 값이 남았는지 모름
      if (latest.get(userId) === next) break // 다음에 화면을 열 때 다시 보냄
    }
  }
  sending.delete(userId)
  return hasSaved
}
