import { describe, expect, it } from 'vitest'
import { historyOf, type ChatTurn } from './chat'

const turn = (question: string, holdReason: ChatTurn['holdReason'] = null): ChatTurn => ({ question, answer: question + ' 답', holdReason })

describe('historyOf (13-1 최근 3턴)', () => {
  it('최근 3턴만 오래된 것부터, 위기, 공격, 답을 못 만든 턴은 뺌', () => {
    const turns = [turn('1'), turn('2'), turn('위기', 'crisis'), turn('3'), turn('공격', 'prompt_attack'), turn('실패', 'llm_error'), turn('4')]
    expect(historyOf(turns)).toEqual([
      { question: '2', answer: '2 답' },
      { question: '3', answer: '3 답' },
      { question: '4', answer: '4 답' },
    ])
  })
  it('범위 밖처럼 다른 이유로 멈춘 턴은 넣음 (이어 묻기 문맥)', () => {
    expect(historyOf([turn('날씨', 'out_of_scope')])).toEqual([{ question: '날씨', answer: '날씨 답' }])
  })
})
