import { getAuthGeneration } from '../../api/client'
import { saveMyGarden } from '../../api/gardens'

type SharedGarden = { stage: number; pet: number | null; login: number }

const latest = new Map<number, SharedGarden>() // 짝꿍에게 보여 줄 가장 최근 값
const saved = new Map<number, string>() // 이번 접속에서 서버에 저장한 값. 화면을 옮겨 다녀도 같은 값을 또 보내지 않게
const sending = new Map<number, Promise<boolean>>() // 보내는 중이면 다른 화면도 같은 결과를 기다림

/** 한 번에 하나씩 보내서, 늦게 끝난 옛 저장이 최근 값을 덮어쓰지 않게 함. 새로 저장한 것이 있으면 true, 가장 최근 값을 못 보냈으면 오류 */
export function shareGarden(userId: number, stage: number, pet: number | null): Promise<boolean> {
  const login = getAuthGeneration()
  if (latest.get(userId)?.login !== login) saved.delete(userId) // 로그아웃한 사이 다른 기기가 저장했을 수 있음
  latest.set(userId, { stage, pet, login })
  const running = sending.get(userId)
  if (running) return running
  const sent = sendLatest(userId).finally(() => sending.delete(userId))
  sending.set(userId, sent)
  return sent
}

async function sendLatest(userId: number): Promise<boolean> {
  let hasSaved = false
  for (;;) {
    const next = latest.get(userId)!
    const value = `${next.stage}:${next.pet}`
    // 보내는 사이 로그아웃했으면 멈춤 (다른 계정의 정원으로 저장되지 않게)
    if (saved.get(userId) === value || next.login !== getAuthGeneration()) return hasSaved
    try {
      await saveMyGarden(next.stage, next.pet)
      saved.set(userId, value)
      hasSaved = true
    } catch (problem) {
      saved.delete(userId) // 서버에 어느 값이 남았는지 모름
      if (latest.get(userId) === next) throw problem // 다시 저장을 누르거나 화면을 열 때 다시 보냄
    }
  }
}
