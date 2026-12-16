import { describe, expect, it } from 'vitest'
import { DAILY_ACTION_QUESTION, nextActions } from './nextActions'

describe('nextActions', () => {
  it('기록이 없으면 그 자리에서 기록하러 가게 함', () => {
    expect(nextActions({ holdReason: 'no_evidence', tools: ['record_review'] })).toEqual({
      links: [{ label: '기록하러 가기', to: '/records' }],
      followUps: [],
    })
  })

  it('기록 답 뒤엔 근거 화면과 오늘의 한 가지 꼬리 질문', () => {
    expect(nextActions({ holdReason: null, tools: ['meal_record'] })).toEqual({
      links: [{ label: '식단 화면 가기', to: '/records/meals' }],
      followUps: [DAILY_ACTION_QUESTION],
    })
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

  it('위기, 약 상담, 범위 밖, 오류 답엔 아무것도 안 붙임', () => {
    for (const holdReason of ['crisis', 'medical', 'out_of_scope', 'llm_error'] as const) {
      expect(nextActions({ holdReason, tools: ['record_review'] })).toEqual({ links: [], followUps: [] })
    }
  })

  it('tools가 없는 예전 답(늦은 답 다시 확인 등)도 깨지지 않음', () => {
    expect(nextActions({ holdReason: null })).toEqual({ links: [], followUps: [] })
  })

  it('식단은 기록이 없거나 분석 중이어도 같은 "식단 화면 가기"', () => {
    expect(nextActions({ holdReason: 'no_evidence', tools: ['meal_record'] }).links).toEqual([
      { label: '식단 화면 가기', to: '/records/meals' },
    ])
  })

  it('설문 답은 LLM 답이든 서버 글(설문 전체, 진단)이든 마이로', () => {
    for (const holdReason of [null, 'no_evidence', 'answer_check_failed'] as const) {
      expect(nextActions({ holdReason, tools: ['survey_answers'] }).links).toEqual([{ label: '마이에서 보기', to: '/my' }])
    }
  })
})
