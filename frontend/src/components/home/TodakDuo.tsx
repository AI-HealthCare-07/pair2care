// frontend/src/components/home/TodakDuo.tsx
// 컨디션을 고르면 카드 위에 잠깐 나오는 토닥이와 말랑이. 토닥이는 곁을 지켜주는 친구, 말랑이는 지금의 나

import { useEffect, useRef } from 'react'
import type { ConditionValue } from '../../api/healthLogs'
import { drawDuo, DUO_HEIGHT, DUO_IMAGES, DUO_WIDTH } from './drawDuo'

// 시안 길이(초)를 조금 빠르게 재생 : 좋음, 보통 2.2초, 나쁨 4.7초. still은 동작 줄이기에서 보여 줄 한 컷
const PLAY: Record<ConditionValue, { length: number; speed: number; still: number }> = {
  2: { length: 2.75, speed: 1.25, still: 0.91 },
  1: { length: 2.75, speed: 1.25, still: 1 },
  0: { length: 7, speed: 1.5, still: 5.85 },
}

let images: Promise<HTMLImageElement[]> | null = null
function loadImages() {
  images ??= Promise.all(
    DUO_IMAGES.map(async (src) => {
      const image = new Image()
      image.src = src
      await image.decode()
      return image
    }),
  ).catch((error: unknown) => {
    images = null // 다음에 누르면 다시 받음
    throw error
  })
  return images
}

/** 다시 누르면 key를 바꿔 처음부터. 화면을 떠나면 멈춤 */
export default function TodakDuo({ value, onEnd }: { value: ConditionValue; onEnd: () => void }) {
  const stage = useRef<HTMLDivElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)

  useEffect(() => {
    const context = canvas.current?.getContext('2d')
    if (!context) return onEnd()
    const { length, speed, still } = PLAY[value]
    const seconds = length / speed
    const isReduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    let frame = 0
    let isGone = false
    loadImages().then((loaded) => {
      if (isGone) return
      if (stage.current) stage.current.style.visibility = 'visible' // 그림을 받기 전에는 안 보이는 흰 바탕이 응원 버튼을 막지 않게
      const start = performance.now()
      const tick = (now: number) => {
        const t = Math.max(0, now - start) / 1000
        if (t >= seconds) return onEnd()
        drawDuo(context, loaded, value, isReduced ? still : t * speed)
        if (stage.current) stage.current.style.opacity = String(Math.min(1, t * 5, (seconds - t) * 3))
        frame = requestAnimationFrame(tick)
      }
      tick(start)
    }, () => {
      if (!isGone) onEnd() // 그림을 못 받으면 조용히 넘어감 (저장과는 상관없음)
    })
    return () => {
      isGone = true
      cancelAnimationFrame(frame)
    }
  }, [value, onEnd])

  return (
    <div ref={stage} className="todak-duo" aria-hidden="true">
      {/* 가려진 응원 버튼이 모르고 눌리지 않게, 흰 바탕을 누르면 둘이 사라짐 */}
      <div className="todak-duo__glow" onClick={onEnd} />
      <canvas ref={canvas} width={DUO_WIDTH} height={DUO_HEIGHT} />
    </div>
  )
}
