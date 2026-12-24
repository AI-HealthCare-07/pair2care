import { useEffect, useState } from 'react'
import { CareIcon, type IconName } from '../common/Icons'
import { maxTriesPerPair, type GameRound } from './GameRound'

// 과일 이모지 대신 선 아이콘 (12/14). 색을 빼도 모양만으로 구별되게 그린 것, 순서는 이모지 때와 같음
const symbols: [IconName, string][] = [
  ['Apple', '사과'], ['Banana', '바나나'], ['Grape', '포도'],
  ['Berry', '딸기'], ['Lemon', '레몬'], ['Pear', '배'],
  ['Cherry', '체리'], ['Kiwi', '키위'], ['Peach', '복숭아'], ['Pineapple', '파인애플'],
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
  const maxAttempts = count * maxTriesPerPair
  const failed = attempts >= maxAttempts && matched.length < cards.length

  useEffect(() => {
    if (second === null) return
    const timer = window.setTimeout(() => {
      setFirst(null)
      setSecond(null)
    }, 850)
    return () => window.clearTimeout(timer)
  }, [second])

  function flip(index: number) {
    if (revealed || failed || second !== null || first === index || matched.includes(index)) return
    if (first === null) {
      setFirst(index)
      return
    }
    setAttempts(attempts + 1)
    const isLast = attempts + 1 === maxAttempts
    if (cards[first] === cards[index]) {
      setMatched([...matched, first, index])
      setFirst(null)
      if (matched.length + 2 === cards.length) onFinish(true)
      else if (isLast) onFinish(false)
    } else {
      setSecond(index)
      if (isLast) onFinish(false)
    }
  }

  return (
    <>
      <p role="status">{matched.length === cards.length ? '모든 짝을 찾았어요! ' : ''}찾은 짝 {matched.length / 2}/{count}, 시도 {attempts}/{maxAttempts}회</p>
      <div className="games-memory">
        {cards.map(([symbol, name], index) => {
          const isMatched = matched.includes(index)
          const isFaceUp = revealed || isMatched || first === index || second === index
          return (
            <button key={index} type="button" data-open={isFaceUp} data-matched={isMatched} data-answer={revealed && !isMatched}
              aria-label={isFaceUp ? `카드 ${index + 1}, ${name}${isMatched ? ', 짝 찾음' : ''}` : `카드 ${index + 1}, 뒤집기`}
              aria-disabled={isFaceUp || failed || second !== null} onClick={() => flip(index)}>
              {isFaceUp ? <CareIcon name={symbol} size={32} /> : <span aria-hidden="true">?</span>}
            </button>
          )
        })}
      </div>
    </>
  )
}
