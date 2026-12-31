import { useEffect, useState } from 'react'
import { preload } from 'react-dom'

/** 토닥이가 물 주는 움직임. start를 부르면 켜지고 끝나면 스스로 꺼짐 (정원, 홈) */
export function useWatering() {
  const [watering, setWatering] = useState(false)

  preload('/garden/todak-water.webp', { as: 'image' }) // 처음 물 줄 때 물방울만 먼저 보이지 않게

  useEffect(() => {
    if (!watering) return
    const timer = window.setTimeout(() => setWatering(false), 3400) // gardenTree.css의 todak-arrive와 같은 시간
    return () => window.clearTimeout(timer)
  }, [watering])

  return { watering, start: () => setWatering(true) }
}
