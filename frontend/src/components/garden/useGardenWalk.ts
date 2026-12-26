import { useEffect, useState } from 'react'
import { dateInSeoul, listChallenges, listChallengeTemplates, type Challenge } from '../../api/challenges'
import { useSeoulToday } from '../../challenges/seoulToday'
import { pickWalkChallenge, walkAfterCheck } from './gardenWalk'

/** 이번 주 걷기. 물방울은 여기서 주지 않고 서버가 이틀 뒤에 줌 (api.md 8-16). null이면 걷기 챌린지가 없음.
 * refreshKey가 늘면 다시 부름. applyCheck : 체크한 뒤의 목록을 이미 알면 다시 부르지 않고 맞춤 (12/25 멘토링) */
export function useGardenWalk(refreshKey = 0) {
  const [walk, setWalk] = useState<Challenge | null | 'loading' | 'error'>('loading')
  const [today] = useSeoulToday()

  useEffect(() => {
    let controller = new AbortController()
    async function load() {
      controller.abort()
      controller = new AbortController()
      const { signal } = controller
      try {
        const [challenges, templates] = await Promise.all([listChallenges(signal), listChallengeTemplates(signal)])
        if (signal.aborted) return
        setWalk(pickWalkChallenge(challenges, templates, dateInSeoul()))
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
  }, [refreshKey, today])

  const applyCheck = (challenges: Challenge[]) => setWalk((current) => walkAfterCheck(current, challenges))
  return { walk, applyCheck }
}
