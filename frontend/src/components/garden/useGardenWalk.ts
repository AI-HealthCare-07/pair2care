import { useEffect, useRef, useState } from 'react'
import { dateInSeoul, listChallenges, listChallengeTemplates, type Challenge } from '../../api/challenges'
import { useSeoulToday } from '../../challenges/seoulToday'
import { pickWalkChallenge, walkAfterCheck } from './gardenWalk'

/** 이번 주 걷기. 물방울은 여기서 주지 않고 서버가 이틀 뒤에 줌 (api.md 8-16). null이면 걷기 챌린지가 없음.
 * refreshKey가 늘면 다시 부름. applyCheck : 체크하거나 취소한 챌린지를 알면 다시 부르지 않고 맞춤 (12/25 멘토링) */
export function useGardenWalk(refreshKey = 0) {
  const [walk, setWalk] = useState<Challenge | null | 'loading' | 'error'>('loading')
  const [today] = useSeoulToday()
  const [retry, setRetry] = useState(0)
  const changed = useRef<Challenge[]>([]) // 불러오는 동안 체크한 챌린지들. 늦게 온 체크 전 목록이 덮지 않게

  useEffect(() => {
    let controller = new AbortController()
    async function load() {
      controller.abort()
      controller = new AbortController()
      const { signal } = controller
      changed.current = []
      try {
        const [challenges, templates] = await Promise.all([listChallenges(signal), listChallengeTemplates(signal)])
        if (signal.aborted) return
        setWalk(changed.current.reduce<Challenge | null>(walkAfterCheck, pickWalkChallenge(challenges, templates, dateInSeoul())))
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
  }, [refreshKey, today, retry])

  const applyCheck = (challenge: Challenge) => {
    changed.current = [...changed.current, challenge]
    if (walk === 'error') setRetry((count) => count + 1) // 처음에 못 불러왔으면 고칠 값이 없어서 다시 부름
    else setWalk((current) => walkAfterCheck(current, challenge))
  }
  return { walk, applyCheck }
}
