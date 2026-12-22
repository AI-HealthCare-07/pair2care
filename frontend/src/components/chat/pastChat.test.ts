import { describe, expect, it } from 'vitest'
import { withDayLabels, withoutShown } from './pastChat'

const past = (id: number, createdAt: string) => ({ id, question: `질문 ${id}`, answer: `답 ${id}`, createdAt })

describe('지난 대화', () => {
  it('KST 날짜가 바뀌는 첫 턴에만 구분선, 오늘은 "오늘"', () => {
    const turns = [
      past(1, '2026-12-20T23:59:00+09:00'),
      past(2, '2026-12-20T15:00:00Z'), // KST로는 21일 0시
      past(3, '2026-12-21T09:00:00+09:00'),
      past(4, '2026-12-22T09:00:00+09:00'),
    ]
    expect(withDayLabels(turns, '2026-12-22').map((turn) => turn.label)).toEqual(['12월 20일', '12월 21일', null, '오늘'])
  })

  it('이 화면에서 이미 보고 있는 턴은 뺌', () => {
    const shown = [{ question: '질문 2', answer: '답 2', holdReason: null }]
    expect(withoutShown([past(1, '2026-12-22T09:00:00+09:00'), past(2, '2026-12-22T09:01:00+09:00')], shown).map((turn) => turn.id)).toEqual([1])
  })
})
