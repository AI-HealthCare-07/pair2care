import { beforeEach, describe, expect, it, vi } from 'vitest'
import { askQuestion, FAILED_TEXT, historyOf, isChatBusy, LATE_TEXT, MAX_CHECKS, MAX_HISTORY_ANSWER, MAX_WAIT_MS, waitAnswer, withRecheckedAnswer, type ChatTurn } from './chat'
import { apiFetch } from './client'
import { waitForTask } from './events'

vi.mock('./client', async (importOriginal) => ({ ...(await importOriginal<typeof import('./client')>()), apiFetch: vi.fn() }))
vi.mock('./events', () => ({ waitForTask: vi.fn() }))

const turn = (question: string, holdReason: ChatTurn['holdReason'] = null): ChatTurn => ({ question, answer: question + ' 답', holdReason, historyAnswer: question + ' 답' })

describe('historyOf (13-1 최근 3턴)', () => {
  it('최근 3턴만 오래된 것부터, 공격, 답을 못 만든 턴은 뺌', () => {
    const turns = [turn('1'), turn('2'), turn('3'), turn('공격', 'prompt_attack'), turn('실패', 'llm_error'), turn('4')]
    expect(historyOf(turns)).toEqual([
      { question: '2', answer: '2 답' },
      { question: '3', answer: '3 답' },
      { question: '4', answer: '4 답' },
    ])
  })
  it('109, 119 안내 앞의 대화는 안 보냄 (안내 뒤 "응"이 옛 되묻기의 답이 되지 않게)', () => {
    expect(historyOf([turn('1'), turn('위기', 'crisis')])).toEqual([])
    expect(historyOf([turn('1'), turn('응급', 'emergency'), turn('2')])).toEqual([{ question: '2', answer: '2 답' }])
  })
  it('500자 넘는 답(답 확인 실패 때 Tool 문장)은 보낼 때만 잘라서 422가 나지 않음', () => {
    const long: ChatTurn = { question: 'q', answer: '가'.repeat(513), holdReason: null, historyAnswer: '가'.repeat(513) }
    expect(historyOf([long])[0].answer).toHaveLength(MAX_HISTORY_ANSWER)
    expect(long.answer).toHaveLength(513) // 화면에 보이는 답은 그대로
  })
  it('범위 밖처럼 다른 이유로 멈춘 턴은 넣음 (이어 묻기 문맥)', () => {
    expect(historyOf([turn('날씨', 'out_of_scope')])).toEqual([{ question: '날씨', answer: '날씨 답' }])
  })
  it('서버가 DB 값으로 쓴 글은 화면엔 그대로, history엔 history_answer만 (#498)', () => {
    const server: ChatTurn = {
      question: '내가 설문에 뭐라고 답했지?',
      answer: "12월 1일 가입 설문에서 이렇게 답하셨어요.\n진단받은 병: 고혈압 진단 '아니요'",
      holdReason: 'no_evidence',
      historyAnswer: '(앱이 저장된 값으로 바로 보여 준 답이라 내용은 넣지 않았어요)',
    }
    const mixed: ChatTurn = { question: '나트륨이랑 진단은?', answer: "나트륨은 1820mg이에요.\n고혈압 진단 '아니요'", holdReason: null, historyAnswer: '나트륨은 1820mg이에요.' }
    const sent = historyOf([server, mixed])
    expect(sent).toEqual([
      { question: server.question, answer: server.historyAnswer },
      { question: mixed.question, answer: '나트륨은 1820mg이에요.' },
    ])
    expect(JSON.stringify(sent)).not.toContain('진단 ')
  })
  it('history_answer가 없는 턴(배포 전 답, null)은 뺌', () => {
    expect(historyOf([{ question: 'q', answer: 'a', holdReason: null }, { ...turn('2'), historyAnswer: null }, turn('3')])).toEqual([{ question: '3', answer: '3 답' }])
  })
})

describe('askQuestion, waitAnswer (13-1, 13-2, #375)', () => {
  const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
  const answer = (status: 'PENDING' | 'COMPLETED' | 'FAILED', text: string | null = null, historyText: string | null = null) =>
    json(200, { task_id: 't1', status, answer: text, hold_reason: null, tools: ['meal_record'], history_answer: historyText })

  beforeEach(() => {
    vi.mocked(apiFetch).mockReset()
    vi.mocked(waitForTask).mockReset().mockResolvedValue(undefined)
  })

  it('202 뒤 SSE를 기다렸다가 같은 작업 ID로 답을 읽음', async () => {
    vi.mocked(apiFetch)
      .mockResolvedValueOnce(json(202, { task_id: 't1', status: 'PENDING' }))
      .mockResolvedValueOnce(answer('PENDING'))
      .mockResolvedValueOnce(answer('COMPLETED', '오늘 나트륨은 1820mg이에요.\n분석 중인 1끼는 합계에 안 들어갔어요.', '오늘 나트륨은 1820mg이에요.'))
    const got = await askQuestion('오늘 나트륨?', [])
    expect(got).toMatchObject({ holdReason: null, tools: ['meal_record'], logType: null }) // 다음 행동 버튼용으로 tools를 그대로 받음
    expect(got.answer).toBe('오늘 나트륨은 1820mg이에요.\n분석 중인 1끼는 합계에 안 들어갔어요.') // 화면엔 서버 문장까지
    expect(got.historyAnswer).toBe('오늘 나트륨은 1820mg이에요.') // history엔 LLM 답만 (answer가 복사되지 않음, #505 리뷰)
    expect(vi.mocked(apiFetch).mock.calls[2][0]).toBe('/chat/answers/t1')
    expect(vi.mocked(waitForTask).mock.calls[0][0]({ task_id: 't1', task_type: 'CHATBOT_ANSWER', target_id: 0, status: 'COMPLETED' })).toBe(true)
  })

  it('위기 표현 200은 기다리지 않고 바로 답', async () => {
    vi.mocked(apiFetch).mockResolvedValueOnce(json(200, { task_id: null, status: 'COMPLETED', answer: '109 안내', hold_reason: 'crisis', tools: [] }))
    expect(await askQuestion('죽고 싶어', [])).toMatchObject({ answer: '109 안내', holdReason: 'crisis', tools: [], logType: null, historyAnswer: null })
  })

  it('109, 119 안내는 기기 시계가 아니라 서버 시각을 들고 있음 (다시 확인하기로 받아도, #639 CodeRabbit)', async () => {
    const serverTime = 'Tue, 22 Dec 2026 00:05:00 GMT'
    const notice = (hold: string) =>
      new Response(JSON.stringify({ task_id: null, status: 'COMPLETED', answer: '안내', hold_reason: hold }), { status: 200, headers: { Date: serverTime } })
    for (const deviceTime of ['2026-12-21T23:05:00Z', '2026-12-22T01:05:00Z']) {
      const now = vi.spyOn(Date, 'now').mockReturnValue(Date.parse(deviceTime)) // 한 시간 느린 기기, 빠른 기기
      vi.mocked(apiFetch).mockResolvedValueOnce(notice('crisis'))
      expect((await askQuestion('죽고 싶어', [])).noticeAt).toBe(Date.parse(serverTime))
      vi.mocked(apiFetch).mockResolvedValueOnce(notice('emergency'))
      expect((await waitAnswer('t1')).noticeAt).toBe(Date.parse(serverTime))
      now.mockRestore()
    }
  })

  it('13-2 log_type을 logType으로 받음 (기록하러 가기를 그 기록 화면으로)', async () => {
    vi.mocked(apiFetch).mockResolvedValueOnce(
      json(200, { task_id: null, status: 'COMPLETED', answer: '혈압 기록이 없어요.', hold_reason: 'no_evidence', tools: ['record_review'], log_type: 'BLOOD_PRESSURE' }),
    )
    expect((await askQuestion('내 혈압 어때?', [])).logType).toBe('BLOOD_PRESSURE')
    expect(apiFetch).toHaveBeenCalledTimes(1)
  })

  it('끝까지 PENDING이면 실패로 확정하지 않고 작업 ID를 들고 있음', async () => {
    vi.mocked(apiFetch).mockImplementation(async () => answer('PENDING'))
    expect(await waitAnswer('t1')).toEqual({ answer: LATE_TEXT, holdReason: null, lateTaskId: 't1' })
    expect(apiFetch).toHaveBeenCalledTimes(MAX_CHECKS)
  })

  it('서버가 확정한 FAILED와 404(10분 지남)는 실패 문장', async () => {
    vi.mocked(apiFetch).mockResolvedValueOnce(answer('FAILED'))
    expect(await waitAnswer('t1')).toEqual({ answer: FAILED_TEXT, holdReason: 'llm_error' })
    vi.mocked(apiFetch).mockResolvedValueOnce(json(404, { detail: '답을 찾을 수 없어요. 다시 물어봐 주세요.' }))
    expect(await waitAnswer('t1')).toEqual({ answer: '답을 찾을 수 없어요. 다시 물어봐 주세요.', holdReason: 'llm_error' })
  })

  it('조회가 느려 1분이 지나면 횟수가 남아도 멈추고 작업 ID를 들고 있음', async () => {
    const now = vi.spyOn(Date, 'now').mockReturnValue(0)
    vi.mocked(apiFetch).mockImplementation(async () => {
      now.mockReturnValue(MAX_WAIT_MS) // 첫 조회에 1분이 걸린 셈
      return answer('PENDING')
    })
    expect(await waitAnswer('t1')).toEqual({ answer: LATE_TEXT, holdReason: null, lateTaskId: 't1' })
    expect(apiFetch).toHaveBeenCalledTimes(1)
    now.mockRestore()
  })

  it('접수 뒤 조회가 500이나 네트워크 오류면 실패로 버리지 않고 작업 ID를 들고 있음', async () => {
    vi.mocked(apiFetch).mockResolvedValueOnce(json(500, { detail: '서버 오류' }))
    expect(await waitAnswer('t1')).toMatchObject({ lateTaskId: 't1' })
    vi.mocked(apiFetch).mockRejectedValueOnce(new TypeError('Failed to fetch'))
    expect(await waitAnswer('t1')).toMatchObject({ lateTaskId: 't1' })
  })

  it('늦은 턴은 history에 안 넣음', () => {
    expect(historyOf([{ question: 'q', answer: LATE_TEXT, holdReason: null, lateTaskId: 't1' }])).toEqual([])
  })
})

describe('다시 확인하기 (#381 현지 리뷰)', () => {
  const late: ChatTurn = { question: '늦은 질문', answer: LATE_TEXT, holdReason: null, lateTaskId: 'task-9' }

  it('받은 답은 그 턴에만 들어가고 질문은 그대로, 작업 ID는 지워짐', () => {
    const turns = [turn('1'), late, turn('3')]
    const next = withRecheckedAnswer(turns, 1, { answer: '이제 온 답', holdReason: null })
    expect(next).toEqual([turn('1'), { question: '늦은 질문', answer: '이제 온 답', holdReason: null }, turn('3')])
    expect(turns[1]).toBe(late) // 원래 배열은 안 바꿈
  })
  it('또 늦으면 새 작업 ID를 들고 있어서 버튼이 남음', () => {
    const next = withRecheckedAnswer([late], 0, { answer: LATE_TEXT, holdReason: null, lateTaskId: 'task-9' })
    expect(next[0].lateTaskId).toBe('task-9')
  })
  it('다시 확인하는 중이거나 답을 기다리는 중엔 새 질문을 막음', () => {
    expect(isChatBusy(null, null)).toBe(false)
    expect(isChatBusy(null, 0)).toBe(true) // 0번 턴 확인 중
    expect(isChatBusy('질문', null)).toBe(true)
  })
})
