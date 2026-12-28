// 챗봇 답 아래 다음 행동 (12/15 멘토링 : 기록을 찾아 주는 데서 끝내지 말고 다음 행동과 근거 화면까지)
// 13-2 tools(이번 답에 쓴 Tool), hold_reason, log_type만 보고 화면이 정함. 서버는 그대로
import type { ChatAnswer } from '../../api/chat'
import { MEALS_TAB, RECORD_TYPES } from '../../records/recordTypes'
import { RECORD_CARD_ID } from '../../records/recordView'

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

// 기록 탭은 위에 카드가 많아서 식단 카드로 바로 내려감 (12/28 현지)
const MEAL_LINK: NextLink = { label: '식단 화면 가기', to: `${MEALS_TAB.path}#${RECORD_CARD_ID}` }

// 기록이 없을 때 : 그 자리에서 기록하러 가게 (12/15 멘토링)
const EMPTY_LINKS: Record<string, NextLink> = {
  record_review: { label: '기록하러 가기', to: '/records' },
  // 식단은 둘 다 "식단 화면 가기" : 분석 중, 음식 안 고름도 no_evidence라 "기록하러"면 같은 사진을 또 올릴 수 있고,
  // 이 링크는 오늘 식단을 열어서 어제 답의 근거로 "보기"라 하면 안 맞음 (#448 현지 리뷰, CodeRabbit)
  meal_record: MEAL_LINK,
  challenge_progress: { label: '챌린지 만들러 가기', to: '/challenges/new' },
  risk_explain: { label: '결과 화면 가기', to: '/prediction' },
  // 설문 답은 설문 전체, 진단 여부를 LLM 없이 서버 글로 답해서 no_evidence로 옴 (12/16). 설문이 없는 사람은 가입 설문 가드가 먼저 보냄
  survey_answers: { label: '마이에서 보기', to: '/my' },
}

// 답이 있을 때 : 숫자의 근거 화면으로
const SOURCE_LINKS: Record<string, NextLink> = {
  record_review: { label: '기록 탭에서 보기', to: '/records' },
  meal_record: MEAL_LINK,
  challenge_progress: { label: '챌린지 보기', to: '/challenges' },
  risk_explain: { label: '결과 화면에서 보기', to: '/prediction' },
  daily_action: { label: '홈 카드에서 보기', to: '/home' },
  survey_answers: { label: '마이에서 보기', to: '/my' }, // 마이 "내 건강 정보"와 같은 글 (#448 후속)
}

// 기록이나 건강 정보를 본 뒤 "그럼 뭘 하면 좋아?"로 잇는 Tool (nutrient_guide는 12/21 QA 36번)
const LEADS_TO_ACTION = new Set(['record_review', 'meal_record', 'risk_explain', 'nutrient_guide'])

/** ask_back.py가 묻는 말의 끝 */
export const ASK_BACK = /(알려 드릴까요|볼까요)\?$/

/** 토닥이 답 끝에 되묻는 말을 바로 누를 수 있는 대답으로 (12/25 멘토링). 되묻지 않은 답이면 null.
 *  서버 ask_back.py Offer.accept와 같은 규칙 : 같은 글이면 서버가 "응"으로 알아봄 */
export function askReply(answer: string): string | null {
  const line = answer.slice(answer.lastIndexOf('\n') + 1)
  if (!ASK_BACK.test(line)) return null
  return line.replace('드신', '먹은').replace('알려 드릴까요?', '알려 주세요').replace('볼까요?', '볼래요')
}

const NONE: NextActions = { links: [], followUps: [] }

/** 기록 Tool이 한 종류만 봤으면(13-2 log_type) 그 기록 화면의 기록 카드로. 기록이 없으면 바로 입력 화면.
 *  CONDITION처럼 기록 화면이 없는 종류, 여러 종류, 예전 답(null)은 기록 탭 첫 화면 그대로 */
function withRecordPage(link: NextLink, tool: string, logType: string | null | undefined, isEmpty: boolean): NextLink {
  const type = tool === 'record_review' ? RECORD_TYPES.find((t) => t.logType === logType) : undefined
  if (!type) return link
  // 기록 탭은 맨 위에 관리 지수, 설문, 챌린지 카드가 있어서 그 기록 카드(#record-card)로 바로 내려감 (12/17 운영 확인)
  return { ...link, to: isEmpty ? `/records/${type.kind}/new` : `/records/${type.kind}#${RECORD_CARD_ID}` }
}

function linksOf(tools: string[], table: Record<string, NextLink>, logType: string | null | undefined, isEmpty: boolean): NextLink[] {
  return tools.flatMap((tool) => (table[tool] ? [withRecordPage(table[tool], tool, logType, isEmpty)] : []))
}

export function nextActions({ answer = '', holdReason, tools = [], logType }: Pick<ChatAnswer, 'holdReason' | 'tools' | 'logType'> & { answer?: string }): NextActions {
  if (holdReason === 'no_evidence') return { links: linksOf(tools, EMPTY_LINKS, logType, true), followUps: [] }
  const links = linksOf(tools, SOURCE_LINKS, logType, false)
  // 답 확인 실패는 Tool fallback_text(DB 값 문장)라 숫자 근거 화면만 붙임, 꼬리 질문은 안 붙임 (#448 현영 리뷰)
  // nutrient_guide만 쓴 답은 개인 기록이 아닌 공식 건강 정보라 정상 답처럼 꼬리 질문을 붙임 (12/22 QA 36번)
  const isGuideOnly = tools.length > 0 && tools.every((tool) => tool === 'nutrient_guide')
  if (holdReason === 'answer_check_failed' && !isGuideOnly) return { links, followUps: [] }
  if (holdReason !== null && holdReason !== 'answer_check_failed') return NONE // 위기, 응급 증상, 공격, 약 상담, 범위 밖, 오류는 붙이지 않음
  // 되물은 답이면 그 대답만 : 오늘의 한 가지 버튼까지 두면 토닥이 묻는 말과 어긋남
  const reply = holdReason === null ? askReply(answer) : null
  if (reply) return { links, followUps: [reply] }
  const followUps =
    tools.some((tool) => LEADS_TO_ACTION.has(tool)) && !tools.includes('daily_action') ? [DAILY_ACTION_QUESTION] : []
  return { links, followUps }
}
