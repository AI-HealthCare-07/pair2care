import { useEffect, useState } from 'react'
import type { GameRound } from './GameRound'

const symbols = [
  ['🍎', '사과'], ['🍌', '바나나'], ['🍇', '포도'],
  ['🍓', '딸기'], ['🍋', '레몬'], ['🍐', '배'],
  ['🍒', '체리'], ['🥝', '키위'], ['🍑', '복숭아'], ['🍍', '파인애플'],
]

function shuffleCards(count: number) {
  const fruits = symbols.slice(0, count)
  const cards = [...fruits, ...fruits]
  for (let i = cards.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1))
    ;[cards[i], cards[j]] = [cards[j], cards[i]]
  }
  return cards
}

export default function MemoryGame({ level, revealed, onFinish }: GameRound) {
  const count = level + 5
  const [cards] = useState(() => shuffleCards(count))
  const [first, setFirst] = useState<number | null>(null)
  const [second, setSecond] = useState<number | null>(null)
  const [matched, setMatched] = useState<number[]>([])
  const [attempts, setAttempts] = useState(0)

  useEffect(() => {
    if (second === null) return
    const timer = window.setTimeout(() => {
      setFirst(null)
      setSecond(null)
    }, 850)
    return () => window.clearTimeout(timer)
  }, [second])

  function flip(index: number) {
    if (revealed || second !== null || first === index || matched.includes(index)) return
    if (first === null) {
      setFirst(index)
      return
    }
    setAttempts(attempts + 1)
    if (cards[first] === cards[index]) {
      setMatched([...matched, first, index])
      setFirst(null)
      if (matched.length + 2 === cards.length) onFinish(true)
    } else {
      setSecond(index)
    }
  }

  return (
    <>
      <p role="status">{matched.length === cards.length ? '모든 짝을 찾았어요! · ' : ''}찾은 짝 {matched.length / 2}/{count} · 시도 {attempts}회</p>
      <div className="games-memory">
        {cards.map(([symbol, name], index) => {
          const isMatched = matched.includes(index)
          const isFaceUp = revealed || isMatched || first === index || second === index
          return (
            <button key={index} type="button" data-open={isFaceUp} data-matched={isMatched} data-answer={revealed && !isMatched}
              aria-label={isFaceUp ? `카드 ${index + 1}, ${name}${isMatched ? ', 짝 찾음' : ''}` : `카드 ${index + 1}, 뒤집기`}
              aria-disabled={isFaceUp || second !== null} onClick={() => flip(index)}>
              <span aria-hidden="true">{isFaceUp ? symbol : '?'}</span>
            </button>
          )
        })}
      </div>
    </>
  )
}
