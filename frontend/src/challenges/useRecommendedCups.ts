// frontend/src/challenges/useRecommendedCups.ts
// 최근 설문(3-2)의 몸무게로 물 잔 수를 계산. 몸무게와 잔 수는 이 화면에서만 쓰고 서버나 짝꿍에게 보내지 않음
import { useEffect, useState } from 'react'
import { healthProfilesApi } from '../api/healthProfilesApi'
import { recommendedCups } from './waterGoal'

/** 물 챌린지일 때만(enabled) 부름. 불러오는 중이면 undefined, 못 불러왔거나 몸무게가 없으면 null */
export function useRecommendedCups(enabled: boolean): number | null | undefined {
  const [cups, setCups] = useState<number | null>()

  useEffect(() => {
    if (!enabled) return
    let isActive = true
    healthProfilesApi.getLatestHealthProfile().then(
      (profile) => {
        if (isActive) setCups(recommendedCups(profile.weight_kg))
      },
      () => {
        if (isActive) setCups(null) // 설문이 없거나 못 불러와도 챌린지는 그대로 쓸 수 있음
      },
    )
    return () => {
      isActive = false
      setCups(undefined) // 다른 습관에 갔다가 다시 고르면 앞 결과를 쓰지 않고 새로 불러올 때까지 기다림 (#626 CodeRabbit)
    }
  }, [enabled])

  return enabled ? cups : null
}
