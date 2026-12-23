import { useEffect } from 'react'
import { gardenStageIndex, type Garden } from '../games/gardenRewards'
import { shareGarden } from './shareGarden'

/** 내 나무 단계와 펫이 바뀌면 짝꿍에게 보이게 서버에 저장 */
export function useShareGarden(userId: number, garden: Garden) {
  const stage = gardenStageIndex(garden.water)
  const pet = garden.activePet
  // 새 기기의 빈 정원이 원래 키우던 정원을 덮어쓰지 않게, 물을 주거나 펫을 산 뒤부터 저장
  const hasGrown = garden.water > 0 || garden.pets.length > 0

  useEffect(() => {
    if (hasGrown) void shareGarden(userId, stage, pet)
  }, [userId, stage, pet, hasGrown])
}
