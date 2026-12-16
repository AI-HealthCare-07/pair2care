// 챗봇 답 아래 다음 행동 (12/15 멘토링 : 기록을 찾아 주는 데서 끝내지 말고 다음 행동과 근거 화면까지)
// 13-2 tools(이번 답에 쓴 Tool)와 hold_reason만 보고 화면이 정함. 서버는 그대로
import type { ChatAnswer } from '../../api/chat'

export interface NextLink {
  label: string
  to: string
}

export interface NextActions {
  links: NextLink[]
  /** 누르면 바로 묻는 꼬리 질문 */
  followUps: string[]
}

/** 오늘의 한 가지 Tool(daily_action) 설명 예시("오늘 뭐 하라고 했지?", "이걸 왜 하라는 거야?")와 같은 뜻. 근거와 출처까지 옴 */
export const DAILY_ACTION_QUESTION = '오늘의 한 가지랑 그 이유 알려 줘'

// 기록이 없을 때 : 그 자리에서 기록하러 가게 (12/15 멘토링)
const EMPTY_LINKS: Record<string, NextLink> = {
  record_review: { label: '기록하러 가기', to: '/records' },
  // 식단은 둘 다 "식단 화면 가기" : 분석 중, 음식 안 고름도 no_evidence라 "기록하러"면 같은 사진을 또 올릴 수 있고,
  // 식단 화면은 오늘만 보여서 어제 답의 근거로 "보기"라 하면 안 맞음 (#448 현지 리뷰, CodeRabbit)
  meal_record: { label: '식단 화면 가기', to: '/records/meals' },
  challenge_progress: { label: '챌린지 만들러 가기', to: '/challenges/new' },
  risk_explain: { label: '결과 화면 가기', to: '/prediction' },
  // 설문 답은 설문 전체, 진단 여부를 LLM 없이 서버 글로 답해서 no_evidence로 옴 (12/16). 설문이 없는 사람은 가입 설문 가드가 먼저 보냄
  survey_answers: { label: '마이에서 보기', to: '/my' },
}

// 답이 있을 때 : 숫자의 근거 화면으로
const SOURCE_LINKS: Record<string, NextLink> = {
  record_review: { label: '기록 탭에서 보기', to: '/records' },
  meal_record: { label: '식단 화면 가기', to: '/records/meals' },
  challenge_progress: { label: '챌린지 보기', to: '/challenges' },
  risk_explain: { label: '결과 화면에서 보기', to: '/prediction' },
  daily_action: { label: '홈 카드에서 보기', to: '/home' },
  survey_answers: { label: '마이에서 보기', to: '/my' }, // 마이 "내 건강 정보"와 같은 글 (#448 후속)
}

// 기록을 본 뒤 "그럼 뭘 하면 좋아?"로 잇는 Tool
const LEADS_TO_ACTION = new Set(['record_review', 'meal_record', 'risk_explain'])

const NONE: NextActions = { links: [], followUps: [] }

export function nextActions({ holdReason, tools = [] }: Pick<ChatAnswer, 'holdReason' | 'tools'>): NextActions {
  if (holdReason === 'no_evidence') {
    const links = tools.flatMap((tool) => (EMPTY_LINKS[tool] ? [EMPTY_LINKS[tool]] : []))
    return { links, followUps: [] }
  }
  const links = tools.flatMap((tool) => (SOURCE_LINKS[tool] ? [SOURCE_LINKS[tool]] : []))
  // 답 확인 실패는 Tool fallback_text(DB 값 문장)라 숫자 근거 화면만 붙임, 꼬리 질문은 안 붙임 (#448 현영 리뷰)
  if (holdReason === 'answer_check_failed') return { links, followUps: [] }
  if (holdReason !== null) return NONE // 위기, 공격, 약 상담, 범위 밖, 오류는 붙이지 않음
  const followUps =
    tools.some((tool) => LEADS_TO_ACTION.has(tool)) && !tools.includes('daily_action') ? [DAILY_ACTION_QUESTION] : []
  return { links, followUps }
}
