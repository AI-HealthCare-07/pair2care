import { useEffect } from 'react'
import { saveMyGarden } from '../../api/gardens'
import { gardenStageIndex, type Garden } from '../games/gardenRewards'

const shared = new Map<number, string>() // 이번 접속에서 서버에 저장한 값. 화면을 옮겨 다녀도 같은 값을 또 보내지 않게

/** 내 나무 단계와 펫이 바뀌면 짝꿍에게 보이게 서버에 저장 */
export function useShareGarden(userId: number, garden: Garden) {
  const stage = gardenStageIndex(garden.water)
  const pet = garden.activePet
  // 새 기기의 빈 정원이 원래 키우던 정원을 덮어쓰지 않게, 물을 주거나 펫을 산 뒤부터 저장
  const hasGrown = garden.water > 0 || garden.pets.length > 0

  useEffect(() => {
    const value = `${stage}:${pet}`
    if (!hasGrown || shared.get(userId) === value) return
    shared.set(userId, value)
    saveMyGarden(stage, pet).catch(() => {
      if (shared.get(userId) === value) shared.delete(userId) // 다음에 화면을 열 때 다시 보냄
    })
  }, [userId, stage, pet, hasGrown])
}
