import { useEffect, useRef, useState } from 'react'
import type { MouseEvent } from 'react'
import { maxPictureMisses, type GameRound } from './GameRound'
import { drawLivingRoom, height, livingRoomName, roomDetails, width } from './livingRoomPicture'

type PictureProps = {
  round: number
  level: number
  changed: boolean
  found: number[]
  revealed: boolean
  locked: boolean
  onPick: (index: number) => void
}

function Picture({ round, level, changed, found, revealed, locked, onPick }: PictureProps) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const missSequence = useRef(0)
  const [miss, setMiss] = useState<{ x: number; y: number; id: number } | null>(null)
  const details = roomDetails(round)
  const title = changed ? '두 번째 그림' : '첫 번째 그림'

  useEffect(() => {
    const context = canvas.current?.getContext('2d')
    if (!context) return
    context.setTransform(2, 0, 0, 2, 0, 0)
    drawLivingRoom(context, changed, level, round)
  }, [round, changed, level])

  useEffect(() => {
    if (!miss) return
    const timeout = window.setTimeout(() => setMiss(null), 650)
    return () => window.clearTimeout(timeout)
  }, [miss])

  function pickAt(event: MouseEvent<HTMLCanvasElement>) {
    if (revealed || locked || found.length === details.length) return
    const bounds = event.currentTarget.getBoundingClientRect()
    const x = (event.clientX - bounds.left) * width / bounds.width
    const y = (event.clientY - bounds.top) * height / bounds.height
    let index = -1
    let closest = 25
    details.forEach((detail, candidate) => {
      const distance = Math.hypot(detail.x - x, detail.y - y)
      if (distance <= closest) {
        closest = distance
        index = candidate
      }
    })
    if (index === -1) {
      missSequence.current += 1
      setMiss({ x, y, id: missSequence.current })
    } else {
      setMiss(null)
    }
    onPick(index)
  }

  return (
    <div>
      <h3>{title}</h3>
      <div className="games-scene">
        <canvas ref={canvas} width={width * 2} height={height * 2}
          aria-label={`${livingRoomName}, ${title}`} onClick={pickAt} />
        {details.map(({ x, y, label, alternate }, index) => {
          const isFound = found.includes(index)
          return (
            <button key={index} type="button" className="games-spot" data-found={isFound} data-answer={revealed && !isFound}
              style={{ left: `${x / width * 100}%`, top: `${y / height * 100}%` }}
              aria-label={`${title}, ${changed ? alternate : label}${isFound ? ', 찾음' : revealed ? ', 정답' : ''}`}
              aria-disabled={isFound || revealed} onClick={() => onPick(index)}>
              {(isFound || revealed) && <span aria-hidden="true">{isFound ? '✓' : index + 1}</span>}
            </button>
          )
        })}
        {miss && !revealed && found.length < details.length && (
          <span key={miss.id} className="games-scene-miss" aria-hidden="true"
            style={{ left: `${miss.x / width * 100}%`, top: `${miss.y / height * 100}%` }}>×</span>
        )}
      </div>
    </div>
  )
}

export default function DifferenceGame({ round, level, revealed, onFinish }: GameRound) {
  const [found, setFound] = useState<number[]>([])
  const [message, setMessage] = useState('')
  const [zoomed, setZoomed] = useState(false)
  const [misses, setMisses] = useState(0)
  const failed = misses >= maxPictureMisses
  const differences = roomDetails(round).length

  function pick(index: number) {
    if (revealed || failed || found.includes(index) || found.length === differences) return
    if (index === -1) {
      setMisses(misses + 1)
      setMessage('이 부분은 같아요.')
      if (misses + 1 === maxPictureMisses) onFinish(false)
      return
    }
    const next = [...found, index]
    setFound(next)
    if (next.length === differences) onFinish(true)
    setMessage(next.length === differences ? '다른 곳을 모두 찾았어요!' : '다른 곳을 하나 찾았어요!')
  }

  return (
    <>
      <div className="games-scene-header">
        <h2 className="games-scene-title">{livingRoomName}</h2>
        <button type="button" aria-pressed={zoomed} aria-controls="games-scene-viewport"
          onClick={() => setZoomed(!zoomed)}>{zoomed ? '원래 크기' : '그림 확대'}</button>
      </div>
      <p role="status">찾은 곳 {found.length}/{differences}, 잘못 누름 {misses}/{maxPictureMisses}{message && `, ${message}`}</p>
      {zoomed && <p className="games-zoom-note">좌우로 밀어서 그림을 살펴보세요.</p>}
      <div id="games-scene-viewport" className="games-scene-viewport" data-zoomed={zoomed}
        role={zoomed ? 'region' : undefined} aria-label={zoomed ? '확대한 비교 그림' : undefined}
        tabIndex={zoomed ? 0 : undefined}>
        <div className="games-scenes">
          <Picture round={round} level={level} changed={false} found={found} revealed={revealed} locked={failed} onPick={pick} />
          <Picture round={round} level={level} changed found={found} revealed={revealed} locked={failed} onPick={pick} />
        </div>
      </div>
    </>
  )
}
