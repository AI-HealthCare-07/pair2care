import { useEffect, useEffectEvent, useState } from 'react'
import { gardenStageIndex, type Garden } from '../games/gardenRewards'
import { shareGarden } from './shareGarden'

/** 내 나무 단계와 펫이 바뀌면 짝꿍에게 보이게 서버에 저장. onSaved : 나무가 다 자라 열린 비밀 열매를 다시 불러오게.
 * hasFailed : 저장하지 못함. 다 자란 나무는 더 바뀌지 않아서 retry로 다시 보냄 */
export function useShareGarden(userId: number, garden: Garden, onSaved?: () => void) {
  const stage = gardenStageIndex(garden.water)
  const pet = garden.activePet
  // 새 기기의 빈 정원이 원래 키우던 정원을 덮어쓰지 않게, 물을 주거나 펫을 산 뒤부터 저장
  const hasGrown = garden.water > 0 || garden.pets.length > 0

  const [hasFailed, setHasFailed] = useState(false)

  function share() {
    shareGarden(userId, stage, pet).then(
      (hasSaved) => {
        setHasFailed(false)
        if (hasSaved) onSaved?.()
      },
      () => {
        setHasFailed(true)
        onSaved?.() // 앞 단계는 저장되고 마지막 값만 실패했을 수 있어서, 열린 열매를 다시 불러옴
      },
    )
  }
  const shareChanged = useEffectEvent(share)

  useEffect(() => {
    if (hasGrown) shareChanged()
  }, [userId, stage, pet, hasGrown])

  return { hasFailed, retry: share }
}
