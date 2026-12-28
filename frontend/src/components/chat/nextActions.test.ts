import { describe, expect, it } from 'vitest'
import { askReply, DAILY_ACTION_QUESTION, nextActions } from './nextActions'

describe('nextActions', () => {
  it('기록이 없으면 그 자리에서 기록하러 가게 함', () => {
    expect(nextActions({ holdReason: 'no_evidence', tools: ['record_review'] })).toEqual({
      links: [{ label: '기록하러 가기', to: '/records' }],
      followUps: [],
    })
  })

  it('기록 답 뒤엔 근거 화면과 오늘의 한 가지 꼬리 질문', () => {
    expect(nextActions({ holdReason: null, tools: ['meal_record'] })).toEqual({
      links: [{ label: '식단 화면 가기', to: '/records/meals#record-card' }],
      followUps: [DAILY_ACTION_QUESTION],
    })
  })

  it('영양소 건강 정보 답 뒤에도 오늘의 한 가지 꼬리 질문 ("나트륨을 줄이려면?", 12/21 QA)', () => {
    expect(nextActions({ holdReason: null, tools: ['nutrient_guide'] })).toEqual({ links: [], followUps: [DAILY_ACTION_QUESTION] })
  })

  it('토닥이 되물었으면 오늘의 한 가지 대신 그 대답을 누르게 함 (12/25 멘토링)', () => {
    const answer = '나트륨은 1,820mg이에요.\n나트륨 줄이는 방법도 알려 드릴까요?'
    expect(nextActions({ answer, holdReason: null, tools: ['meal_record'] })).toEqual({
      links: [{ label: '식단 화면 가기', to: '/records/meals#record-card' }],
      followUps: ['나트륨 줄이는 방법도 알려 주세요'],
    })
    expect(nextActions({ answer, holdReason: 'medical', tools: [] }).followUps).toEqual([])
  })

  it('되묻는 말을 사용자가 하는 말로 바꿈 (서버 ask_back.py Offer.accept와 같게)', () => {
    expect(askReply('짬뽕이 더 짜요.\n오늘 드신 나트륨도 볼까요?')).toBe('오늘 먹은 나트륨도 볼래요')
    expect(askReply('국물을 조금 남겨 보는 건 어때요?')).toBeNull()
    expect(askReply('')).toBeNull()
  })

  it('오늘의 한 가지를 이미 답했으면 같은 질문을 다시 권하지 않음', () => {
    expect(nextActions({ holdReason: null, tools: ['record_review', 'daily_action'] }).followUps).toEqual([])
  })

  it('답 확인 실패는 DB 값 문장이라 근거 화면만 붙이고 꼬리 질문은 안 붙임', () => {
    expect(nextActions({ holdReason: 'answer_check_failed', tools: ['record_review'] })).toEqual({
      links: [{ label: '기록 탭에서 보기', to: '/records' }],
      followUps: [],
    })
  })

  it('영양소 건강 정보만 쓴 답은 답 확인에 걸려도 꼬리 질문을 붙임, 기록이 섞이면 안 붙임 (12/22 QA)', () => {
    expect(nextActions({ holdReason: 'answer_check_failed', tools: ['nutrient_guide'] }).followUps).toEqual([DAILY_ACTION_QUESTION])
    expect(nextActions({ holdReason: 'answer_check_failed', tools: ['nutrient_guide', 'meal_record'] }).followUps).toEqual([])
    expect(nextActions({ holdReason: 'answer_check_failed', tools: [] }).followUps).toEqual([])
  })

  it('위기, 응급 증상, 약 상담, 범위 밖, 오류 답엔 아무것도 안 붙임', () => {
    for (const holdReason of ['crisis', 'emergency', 'medical', 'out_of_scope', 'llm_error'] as const) {
      expect(nextActions({ holdReason, tools: ['record_review'] })).toEqual({ links: [], followUps: [] })
    }
  })

  it('tools가 없는 예전 답(늦은 답 다시 확인 등)도 깨지지 않음', () => {
    expect(nextActions({ holdReason: null })).toEqual({ links: [], followUps: [] })
  })

  it('식단은 기록이 없거나 분석 중이어도 같은 "식단 화면 가기"', () => {
    expect(nextActions({ holdReason: 'no_evidence', tools: ['meal_record'] }).links).toEqual([
      { label: '식단 화면 가기', to: '/records/meals#record-card' },
    ])
  })

  it('설문 답은 LLM 답이든 서버 글(설문 전체, 진단)이든 마이로', () => {
    for (const holdReason of [null, 'no_evidence', 'answer_check_failed'] as const) {
      expect(nextActions({ holdReason, tools: ['survey_answers'] }).links).toEqual([{ label: '마이에서 보기', to: '/my' }])
    }
  })

  it('기록을 한 종류만 봤으면(log_type) 그 기록 화면으로, 기록이 없으면 바로 입력 화면으로', () => {
    expect(nextActions({ holdReason: 'no_evidence', tools: ['record_review'], logType: 'BLOOD_PRESSURE' }).links).toEqual([
      { label: '기록하러 가기', to: '/records/blood-pressure/new' },
    ])
    expect(nextActions({ holdReason: null, tools: ['record_review'], logType: 'STEPS' }).links).toEqual([
      { label: '기록 탭에서 보기', to: '/records/steps#record-card' }, // 맨 위 카드 말고 그 기록 카드로 바로 (12/17 운영 확인)
    ])
  })

  it('기록 화면이 없는 CONDITION, 여러 종류(null)는 기록 탭 첫 화면 그대로', () => {
    for (const logType of ['CONDITION', null, undefined]) {
      expect(nextActions({ holdReason: 'no_evidence', tools: ['record_review'], logType }).links).toEqual([
        { label: '기록하러 가기', to: '/records' },
      ])
    }
  })

  it('log_type은 기록 Tool 버튼에만 씀 (같은 답의 식단 버튼은 그대로)', () => {
    expect(nextActions({ holdReason: null, tools: ['record_review', 'meal_record'], logType: 'WEIGHT' }).links).toEqual([
      { label: '기록 탭에서 보기', to: '/records/weight#record-card' },
      { label: '식단 화면 가기', to: '/records/meals#record-card' },
    ])
  })
})
