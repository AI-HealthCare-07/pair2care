import { useEffect, useEffectEvent, useState } from 'react'
import { dateInSeoul, listChallenges, listChallengeTemplates, readChallengeProgress } from '../../api/challenges'
import { weekStartOf } from '../../challenges/progress'
import { useSeoulToday } from '../../challenges/seoulToday'
import type { GardenAction } from '../games/gardenRewards'
import { pickWalkChallenge, type GardenWalk } from './gardenWalk'

/** 이번 주 걷기를 불러오고, 새로 체크한 만큼 물방울을 줌. null이면 걷기 챌린지가 없음. refreshKey : 체크하거나 취소하면 늘어남 */
export function useGardenWalk(updateGarden: (action: GardenAction) => Promise<boolean>, refreshKey: number, needsPartner = false) {
  const [walk, setWalk] = useState<GardenWalk | null | 'loading' | 'error'>('loading')
  const [today] = useSeoulToday()

  const show = useEffectEvent((next: GardenWalk | null, week: string) => {
    setWalk(next)
    if (!next) return
    const { checked, target } = next.challenge.this_week
    void updateGarden({ type: 'walk', week, walks: Math.min(checked, target) })
  })

  useEffect(() => {
    let controller = new AbortController()
    async function load() {
      controller.abort()
      controller = new AbortController()
      const { signal } = controller
      const week = weekStartOf(dateInSeoul())
      try {
        const [challenges, templates] = await Promise.all([listChallenges(signal), listChallengeTemplates(signal)])
        const challenge = pickWalkChallenge(challenges, templates)
        // 짝꿍 기록을 못 불러와도 내 걷기와 물방울은 그대로 보여 줌
        const partner = needsPartner && challenge?.mode === 'PAIR'
          ? await readChallengeProgress(challenge.id, week, signal).then(
            ({ members }) => members.find(({ is_me }) => !is_me) ?? null, () => 'error' as const)
          : null
        if (signal.aborted) return
        show(challenge && { challenge, partner }, week)
      } catch {
        // 다시 부르다 실패하면 보던 기록을 그대로 둠
        if (!signal.aborted) setWalk((current) => (current === 'loading' ? 'error' : current))
      }
    }
    const onVisible = () => {
      if (document.visibilityState === 'visible') void load()
    }
    void load()
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      controller.abort()
      document.removeEventListener('visibilitychange', onVisible)
    }
  }, [refreshKey, today, needsPartner])

  return walk
}
