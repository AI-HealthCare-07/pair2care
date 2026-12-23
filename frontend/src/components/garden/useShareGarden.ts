import { useEffect, useEffectEvent } from 'react'
import { gardenStageIndex, type Garden } from '../games/gardenRewards'
import { shareGarden } from './shareGarden'

/** 내 나무 단계와 펫이 바뀌면 짝꿍에게 보이게 서버에 저장. onSaved : 나무가 다 자라 열린 비밀 열매를 다시 불러오게 */
export function useShareGarden(userId: number, garden: Garden, onSaved?: () => void) {
  const stage = gardenStageIndex(garden.water)
  const pet = garden.activePet
  // 새 기기의 빈 정원이 원래 키우던 정원을 덮어쓰지 않게, 물을 주거나 펫을 산 뒤부터 저장
  const hasGrown = garden.water > 0 || garden.pets.length > 0

  const share = useEffectEvent(async () => {
    if (await shareGarden(userId, stage, pet)) onSaved?.()
  })

  useEffect(() => {
    if (hasGrown) void share()
  }, [userId, stage, pet, hasGrown])
}
