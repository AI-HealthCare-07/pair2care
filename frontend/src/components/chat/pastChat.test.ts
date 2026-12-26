import { afterEach, describe, expect, it } from 'vitest'
import askBack from '../../../../ai_worker/chatbot/ask_back.py?raw'
import pipeline from '../../../../ai_worker/chatbot/pipeline.py?raw'
import { historyOf } from '../../api/chat'
import { PAST_ANSWER, rememberNotice, todayTurns, withDayLabels, withoutShown } from './pastChat'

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

  it('오늘 대화만 이어 묻고, 답 내용은 빼고 되묻기 한 줄만 보냄', () => {
    const turns = [
      { ...past(1, '2026-12-21T23:59:00+09:00'), answer: '어제 답\n혈압 기준도 알려 드릴까요?' },
      { ...past(2, '2026-12-22T09:00:00+09:00'), answer: "고혈압 진단 '아니요'로 답하셨어요." },
      { ...past(3, '2026-12-22T09:01:00+09:00'), answer: '이번 주 혈압은 평균 130.5예요.\n혈압 기준도 알려 드릴까요?' },
    ]
    const sent = historyOf(todayTurns(turns, '2026-12-22'))
    expect(sent).toEqual([
      { question: '질문 2', answer: PAST_ANSWER },
      { question: '질문 3', answer: `${PAST_ANSWER}\n혈압 기준도 알려 드릴까요?` },
    ])
    expect(JSON.stringify(sent)).not.toMatch(/진단|130/)
  })

  it('서버의 되묻는 말과 한 줄 문장이 바뀌면 여기서 걸림 (ask_back.py, pipeline.py)', () => {
    expect(pipeline).toContain(`"${PAST_ANSWER}"`)
    // 어미로 고르지 않고 물음표로 끝나는 말을 다 모음. "응" 대신 묻는 질문(question)은 뒤에 붙지 않으니 존댓말만
    const offers = [...askBack.matchAll(/"([^"\n]+요\?)"/g)].map((match) => match[1]).filter((text) => text !== '알려 드릴까요?' && text !== '볼까요?') // 버튼 글을 만드는 replace는 뺌
    expect(offers).toHaveLength(12) // 나트륨, 당류, 탄수화물 먹는 법 / 오늘 드신 것 / 적은 음식 / 혈압, 혈당 기준 / 혈압, 혈당 기록 / 챌린지 / 이번 주 기록 / 오늘의 한 가지
    for (const offer of offers) {
      const [turn] = todayTurns([{ ...past(1, '2026-12-22T09:00:00+09:00'), answer: `답\n${offer}` }], '2026-12-22')
      expect(turn.historyAnswer).toBe(`${PAST_ANSWER}\n${offer}`)
    }
  })

  it('다시 들어온 뒤 나눈 대화가 더 최근이고, 위기 안내가 나오면 그 앞은 안 보냄', () => {
    const today = todayTurns([past(1, '2026-12-22T09:00:00+09:00')], '2026-12-22')
    const now = { question: '지금', answer: 'a', holdReason: null, historyAnswer: 'a' }
    expect(historyOf([...today, now]).map((turn) => turn.question)).toEqual(['질문 1', '지금'])
    expect(historyOf([...today, { ...now, holdReason: 'crisis' }])).toEqual([])
  })

  afterEach(() => rememberNotice(0))
  it('109, 119 안내를 받고 나갔다 들어오면 안내 앞 대화에는 안 이어짐', () => {
    const turns = [past(1, '2026-12-22T09:00:00+09:00'), past(2, '2026-12-22T09:10:00+09:00')]
    rememberNotice(Date.parse('2026-12-22T09:05:00+09:00'))
    expect(todayTurns(turns, '2026-12-22').map((turn) => turn.question)).toEqual(['질문 2'])
  })

  it('안내 시각은 초까지라 같은 초의 대화는 앞인지 뒤인지 몰라서 뺌', () => {
    const turns = [past(1, '2026-12-22T09:05:00.250+09:00'), past(2, '2026-12-22T09:05:01+09:00')]
    // 실제 안내는 09:05:00.800. Date 헤더가 없으면 밀리초까지 있는 기기 시각이 들어옴 (#657 CodeRabbit)
    for (const noticeAt of ['2026-12-22T09:05:00+09:00', '2026-12-22T09:05:00.800+09:00']) {
      rememberNotice(Date.parse(noticeAt))
      expect(todayTurns(turns, '2026-12-22').map((turn) => turn.question)).toEqual(['질문 2'])
    }
  })

  it('이 화면에서 이미 보고 있는 턴은 뺌', () => {
    const shown = [{ question: '질문 2', answer: '답 2', holdReason: null }]
    expect(withoutShown([past(1, '2026-12-22T09:00:00+09:00'), past(2, '2026-12-22T09:01:00+09:00')], shown).map((turn) => turn.id)).toEqual([1])
  })
})
