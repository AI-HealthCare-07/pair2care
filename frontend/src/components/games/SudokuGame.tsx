import { useState } from 'react'
import { maxSudokuMistakes, type GameRound } from './GameRound'

const puzzles = [
  ['1004040220400301', '2003030110300402'],
  ['0004300021034001', '0400004030044230'],
  ['1004000020034001', '2003100000240200'],
  ['1034000000004001', '0010030230004000'],
  ['0000300201400000', '0010000001204000'],
]

const digits = [1, 2, 3, 4]

function hasConflicts(cells: number[], index: number) {
  const row = Math.floor(index / 4)
  const column = index % 4
  return cells[index] !== 0 && cells.some((value, other) => {
    if (other === index || value !== cells[index]) return false
    const otherRow = Math.floor(other / 4)
    const otherColumn = other % 4
    return row === otherRow || column === otherColumn ||
      (Math.floor(row / 2) === Math.floor(otherRow / 2) && Math.floor(column / 2) === Math.floor(otherColumn / 2))
  })
}

function solve(puzzle: number[]): number[] | undefined {
  const index = puzzle.indexOf(0)
  if (index === -1) return puzzle

  for (const digit of digits) {
    const next = [...puzzle]
    next[index] = digit
    if (!hasConflicts(next, index)) {
      const answer = solve(next)
      if (answer) return answer
    }
  }
}

export default function SudokuGame({ round, level, revealed, onFinish }: GameRound) {
  const variants = puzzles[level - 1]
  const [puzzle] = useState(() => Array.from(variants[round % variants.length], Number))
  const [cells, setCells] = useState(puzzle)
  const [selected, setSelected] = useState<number | null>(null)
  const [mistakes, setMistakes] = useState(0)
  const failed = mistakes >= maxSudokuMistakes
  const displayed = revealed ? solve(puzzle) ?? puzzle : cells
  const conflict = cells.some((_, index) => hasConflicts(cells, index))
  const solved = !cells.includes(0) && !conflict

  function enter(value: number, index = selected) {
    if (revealed || failed || index === null || puzzle[index] || solved || cells[index] === value) return
    const next = cells.map((cell, position) => position === index ? value : cell)
    setCells(next)
    if (hasConflicts(next, index)) {
      setMistakes(mistakes + 1)
      if (mistakes + 1 === maxSudokuMistakes) onFinish(false)
      return
    }
    if (!next.includes(0) && !next.some((_, position) => hasConflicts(next, position))) onFinish(true)
  }

  return (
    <>
      <div className="games-sudoku" role="group" aria-label="4×4 스도쿠">
        {displayed.map((value, index) => (
          <button key={index} type="button" data-given={Boolean(puzzle[index])}
            data-conflict={!revealed && hasConflicts(cells, index)} data-answer={revealed && !puzzle[index]}
            aria-pressed={!revealed && selected === index} aria-disabled={revealed || failed}
            aria-label={`${Math.floor(index / 4) + 1}행 ${index % 4 + 1}열, ${value || '빈칸'}${puzzle[index] ? ', 고정 숫자' : ''}${revealed && !puzzle[index] ? ', 정답' : !revealed && hasConflicts(cells, index) ? ', 중복' : ''}`}
            onClick={() => { if (!revealed && !failed) setSelected(index) }}
            onKeyDown={(event) => {
              const digit = Number(event.key)
              if (digits.includes(digit)) enter(digit, index)
              if (event.key === 'Backspace' || event.key === 'Delete') enter(0, index)
            }}>
            {value || ''}
          </button>
        ))}
      </div>
      <div className="games-keypad" role="group" aria-label="숫자 입력">
        {[...digits, 0].map((value) => (
          <button key={value} type="button" disabled={revealed || failed || selected === null || Boolean(puzzle[selected]) || solved}
            onClick={() => enter(value)}>{value || '지우기'}</button>
        ))}
      </div>
      <p role="status">{revealed ? '채워진 숫자로 정답을 확인하세요.' : solved ? '스도쿠를 완성했어요!' : `${conflict ? '겹치는 숫자가 있어요.' : '빈칸을 선택하고 숫자를 입력하세요.'} 겹친 숫자 ${mistakes}/${maxSudokuMistakes}`}</p>
    </>
  )
}
