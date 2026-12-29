import { useEffect, useRef, useState } from 'react'
import type { CSSProperties } from 'react'
import { catIllustrations, drawCat } from './catIllustrations'
import type { GameRound } from './GameRound'

const side = 5
const tiles = Array.from({ length: side * side }, (_, index) => index)

function hideCats(count: number) {
  const available = [...tiles]
  const cats = new Map<number, number>()
  while (cats.size < count) {
    const index = Math.floor(Math.random() * available.length)
    const [tile] = available.splice(index, 1)
    cats.set(tile, cats.size % catCoats.length)
  }
  return cats
}

const catCoats = ['치즈태비', '삼색이', '턱시도', '회색태비', '샴', '검은 고양이']

export function CatArt({ coat, action, idle = false }: { coat: number; action?: (typeof catActions)[number]; idle?: boolean }) {
  const body = useRef<HTMLCanvasElement>(null)
  const face = useRef<HTMLCanvasElement>(null)
  const { x, y, fur } = catIllustrations[coat]

  useEffect(() => {
    const bodyContext = body.current?.getContext('2d')
    const faceContext = face.current?.getContext('2d')
    if (bodyContext) drawCat(bodyContext, coat, false)
    if (faceContext) drawCat(faceContext, coat, true)
  }, [coat])

  const style = { '--cat-x': `${x}%`, '--cat-y': `${y}%`, '--fur': fur, '--cat-delay': `${coat * -0.43}s` } as CSSProperties
  return (
    <span className="games-cat-illustration games-cat-groom" data-action={action} data-idle={idle || undefined} style={style} aria-hidden="true">
      <canvas ref={body} width={200} height={200} />
      <span className="games-cat-face">
        <canvas ref={face} width={200} height={200} />
        {action === 'yawn' && <span className="games-cat-mouth" />}
        {action === 'lick' && <span className="games-cat-tongue" />}
      </span>
      {action === 'wash' && <>
        <span className="games-cat-paw games-cat-paw--left" />
        <span className="games-cat-paw games-cat-paw--right" />
      </>}
      {action === 'lick' && <span className="games-cat-paw games-cat-paw--lick" />}
      {action === 'scratch' && <span className="games-cat-paw games-cat-paw--scratch" />}
    </span>
  )
}

const catActions = ['wash', 'yawn', 'lick', 'scratch'] as const
const catActionLabels = {
  wash: '세수하는 중',
  yawn: '하품하는 중',
  lick: '발바닥을 핥는 중',
  scratch: '뒷발로 귀를 긁는 중',
}

export default function CatMemoryGame({ level, revealed, onFinish }: GameRound) {
  const count = level + 5
  const [cats] = useState(() => hideCats(count))
  const [phase, setPhase] = useState<'memorize' | 'pick' | 'result'>('memorize')
  const [seconds, setSeconds] = useState(count)   // 고양이 수만큼 보여 준 뒤 저절로 숨음
  const [selected, setSelected] = useState<number[]>([])
  const reviewing = phase === 'result' || revealed
  const foundCats = selected.filter((index) => cats.has(index))
  const correct = foundCats.length

  useEffect(() => {
    if (phase !== 'memorize' || revealed) return
    const timer = window.setTimeout(() => {
      setSeconds(seconds - 1)
      if (seconds === 1) setPhase('pick')
    }, 1000)
    return () => window.clearTimeout(timer)
  }, [phase, revealed, seconds])

  function pick(index: number) {
    if (reviewing || phase !== 'pick') return
    if (selected.includes(index)) {
      setSelected(selected.filter((tile) => tile !== index))
    } else if (selected.length < count) {
      const next = [...selected, index]
      setSelected(next)
      if (next.length === count && next.every((tile) => cats.has(tile))) {
        setPhase('result')
        onFinish(true)
      }
    }
  }

  return (
    <>
      <p role="status">
        {!reviewing && phase === 'memorize' && <>고양이 {count}마리의 위치를 기억하세요. <strong aria-hidden="true">{seconds}초</strong></>}
        {!reviewing && phase === 'pick' && `고양이가 있던 칸 선택 (${selected.length}/${count})`}
        {reviewing && `고양이 ${count}마리 중 ${correct}마리를 찾았어요.`}
      </p>
      <div className="games-cats" role="group" aria-label="고양이 찾기 5×5 보드">
        {tiles.map((index) => {
          const isSelected = selected.includes(index)
          const coat = reviewing || phase !== 'pick' ? cats.get(index) : undefined
          const showsCat = coat !== undefined
          const result = reviewing && (isSelected ? (showsCat ? 'correct' : 'wrong') : showsCat ? 'missed' : '')
          const position = `${Math.floor(index / side) + 1}행 ${index % side + 1}열`
          const action = !revealed && result === 'correct' ? catActions[foundCats.indexOf(index) % catActions.length] : undefined
          const detail = showsCat ? `, 고양이, ${catCoats[coat]}${action ? ', ' + catActionLabels[action] : ''}` : ''
          return (
            <button key={index} type="button" onClick={() => pick(index)}
              aria-disabled={reviewing || phase !== 'pick' || (!isSelected && selected.length === count)}
              aria-pressed={!reviewing && phase === 'pick' ? isSelected : undefined}
              aria-label={position + detail}
              data-result={result || undefined}>
              {showsCat ? <CatArt coat={coat} action={action} idle={!reviewing && phase === 'memorize'} /> : (
                <span aria-hidden="true">{isSelected ? (reviewing ? '×' : '✓') : '·'}</span>
              )}
              {result === 'correct' && <span className="games-cat-check" aria-hidden="true">✓</span>}
            </button>
          )
        })}
      </div>
      {!reviewing && (
        <button className="games-cat-action" type="button" disabled={phase !== 'pick' || selected.length !== count}
          onClick={() => {
            setPhase('result')
            onFinish(false)
          }}>채점하기</button>
      )}
    </>
  )
}
