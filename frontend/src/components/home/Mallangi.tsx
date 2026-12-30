// frontend/src/components/home/Mallangi.tsx
// 오늘의 나를 표현하는 말랑이. 같은 말랑이가 컨디션에 따라 색과 자세만 달라짐 (좋고 나쁨을 평가하지 않음)
// 그림과 움직임은 12/30 확정 시안(mood.html)을 그대로 옮김

import { useLayoutEffect, useRef } from 'react'
import type { ConditionValue } from '../../api/healthLogs'

export default function Mallangi({ value, size = 22 }: { value: ConditionValue; size?: number }) {
  const id = `mallangi-${value}-${size}` // 버튼과 확대 그림이 같이 있어도 겹치지 않게
  return (
    <svg className="mallangi" width={size} height={size} viewBox="0 0 48 48" aria-hidden="true" focusable="false">
      {value === 2 && <>
        <defs>
        <linearGradient id={id} x2=".35" y2="1">
        <stop stopColor="#2BD3A7"/>
        <stop offset="1" stopColor="#00856F"/>
        </linearGradient>
        </defs>
        <ellipse data-part="shadow" cx="24" cy="44" rx="12" ry="2" fill="#E3E5F6"/>
        <g data-part="body">
        <path d="M14 27L8 34M31 26L39 30M11 22Q5 21 3 14M36 19Q42 16 42 10" fill="none" stroke="#009D80" strokeLinecap="round" strokeWidth="5"/>
        <path d="M7 22C6 10 14 4 24 4C34 4 41 13 40 22C39 31 31 34 22 34C13 34 8 30 7 22" fill={`url(#${id})`}/>
        <path d="M13 17Q16 11 19 16M27 15Q29 9 33 14" fill="none" stroke="#20204B" strokeLinecap="round" strokeWidth="2.7"/>
        <path d="M18 21L29 19C29 30 20 31 18 21" fill="#20204B"/>
        <path d="M21 26Q24 23 27 25Q24 29 21 26" fill="#FF8796"/>
        </g>
        <path data-part="star" d="M6 1L7.6 5L11 6L7.6 7.3L6 11L4.6 7.3L1 6L4.6 5Z" fill="#FFB224"/>
      </>}
      {value === 1 && <>
        <defs>
        <linearGradient id={id} x2=".35" y2="1">
        <stop stopColor="#FFC04C"/>
        <stop offset="1" stopColor="#E17C06"/>
        </linearGradient>
        </defs>
        <ellipse cx="24" cy="44" rx="12" ry="2" fill="#E3E5F6"/>
        <ellipse cx="15" cy="41" rx="5" ry="2.7" fill="#DE790C"/>
        <ellipse cx="33" cy="41" rx="5" ry="2.7" fill="#DE790C"/>
        <path d="M10 24L5 32" stroke="#ED930D" strokeLinecap="round" strokeWidth="5"/>
        <path data-part="arm" d="M38 24L43 32" fill="none" stroke="#ED930D" strokeLinecap="round" strokeWidth="5"/>
        <path d="M6 29C6 16 13 7 24 7S42 16 42 29Q42 41 24 41T6 29" fill={`url(#${id})`}/>
        <path d="M16 22V24M32 22V24" fill="none" stroke="#20204B" strokeLinecap="round" strokeWidth="3.3"/>
        <path d="M20 28Q24 32 28 28" fill="none" stroke="#20204B" strokeLinecap="round" strokeWidth="2.5"/>
      </>}
      {value === 0 && <>
        <defs>
        <linearGradient id={id} x2=".35" y2="1">
        <stop stopColor="#AB93FF"/>
        <stop offset="1" stopColor="#6942C9"/>
        </linearGradient>
        </defs>
        <ellipse cx="24" cy="42" rx="22" ry="2" fill="#E3E5F6"/>
        <ellipse cx="7" cy="39" rx="6.7" ry="3" fill="#7951CF"/>
        <ellipse cx="41" cy="39" rx="6.7" ry="3" fill="#7951CF"/>
        <path d="M5 36C5 32 8 32 10 27C14 16 33 16 38 27C40 32 43 32 43 36Q43 41 24 41T5 36" fill={`url(#${id})`}/>
        <path d="M13 32Q16 33.5 19 33M29 33Q32 33.5 35 32" fill="none" stroke="#20204B" strokeLinecap="round" strokeWidth="2.8"/>
        <ellipse cx="24" cy="36" rx="2.2" ry="1.5" fill="#20204B"/>
        <path data-part="smoke" d="M38 21Q44 20 42 16Q40 12 45 11" fill="none" stroke="#9788DB" strokeLinecap="round" strokeWidth="2.5"/>
      </>}
    </svg>
  )
}

const LENGTH = 1550 // ms
const clamp = (x: number) => Math.max(0, Math.min(1, x))
const wave = (x: number) => Math.sin(Math.PI * x)

/** 누른 지 t ms 뒤의 모습. 처음 230ms에 튀어나와 160~1240ms에 움직이고 1300ms부터 사라짐 */
function paint(pop: HTMLElement, value: ConditionValue, t: number, isReduced: boolean) {
  const out = clamp((t - 1300) / 250)
  if (isReduced) {
    pop.style.opacity = String(1 - out)
    return
  }
  const show = 1 - (1 - clamp(t / 230)) ** 3
  const scale = (0.2 + 0.8 * show + 0.08 * wave(clamp(t / 310))) * (1 - 0.36 * out * out)
  pop.style.opacity = String(clamp(t / 90) * (1 - out))
  pop.style.transform = `translateY(${(1 - show) * 86 + out * out * 12}px) scale(${scale})`

  const u = clamp((t - 160) / 1080)
  const set = (part: string, name: string, attribute: string) =>
    pop.querySelector(`[data-part="${part}"]`)?.setAttribute(name, attribute)
  if (value === 2) {
    // 두 번 폴짝
    const z = (u * 2) % 1
    const height = 4 * z * (1 - z)
    const squash = wave(z * 2) * 0.055
    set('body', 'transform', `translate(24 ${34 - 11 * height}) rotate(${wave(u * 4) * 9}) scale(${1 - squash} ${1 + squash}) translate(-24 -34)`)
    set('shadow', 'rx', String(12 - 6 * height))
    set('star', 'transform', `translate(0 ${-9 * height}) rotate(${u * 360} 6 6)`)
  } else if (value === 1) {
    // 몸을 기울이고 한 팔로 인사
    const hold = wave(clamp(u * 4) / 2) * wave(clamp((1 - u) * 4) / 2)
    set('arm', 'transform', `rotate(${(-108 + 25 * wave(6 * u)) * hold} 38 24)`)
    const svg = pop.querySelector('svg')
    if (svg) svg.style.transform = `rotate(${-5 * hold}deg)`
  } else {
    // 몸은 그대로, 연기만 스르르
    const v = (u * 1.65) % 1
    set('smoke', 'd', `M38 21 Q${46 - 6 * v} 19 41 15 T44 8`)
    set('smoke', 'transform', `translate(${-5 * v} ${-14 * v})`)
    set('smoke', 'opacity', String(Math.min(1, (1 - v) * 3, u < 0.5 ? 1 : v * 5)))
  }
}

/** 고른 버튼 위에 크게 나왔다 사라지는 말랑이. 다시 누르면 key를 바꿔 처음부터. 화면을 떠나면 멈춤 */
export function MallangiPop({ value, left, top, onEnd }: { value: ConditionValue; left: number; top: number; onEnd: () => void }) {
  const ref = useRef<HTMLSpanElement>(null)

  useLayoutEffect(() => {
    const pop = ref.current
    if (!pop) return
    const isReduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    const start = performance.now()
    let frame = 0
    const tick = (now: number) => {
      const t = Math.max(0, now - start)
      if (t >= LENGTH) return onEnd()
      paint(pop, value, t, isReduced)
      frame = requestAnimationFrame(tick)
    }
    tick(start)
    return () => cancelAnimationFrame(frame)
  }, [value, onEnd])

  return (
    <span ref={ref} className="mallangi-pop" style={{ left, top }} aria-hidden="true">
      <Mallangi value={value} size={122} />
    </span>
  )
}
