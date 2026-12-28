// frontend/src/api/chat.mock.ts
// 가짜 모드 챗봇 답. 낱말만 보고 공통 틀 7절 문장이나 Tool 답 예시를 돌려줌 (진짜는 워커가 Tool과 LLM으로 만듦)
import { INDEX_NAME } from '../prediction/labels'
import { dateInSeoul } from './challenges'
import type { ChatAnswer, PastPage } from './chat'

const SCOPE = `저는 건강 기록, 식단, 챌린지, ${INDEX_NAME} 결과를 같이 볼 수 있어요.`

export async function askQuestion(question: string, lastAnswer = ''): Promise<ChatAnswer> {
  await new Promise((resolve) => setTimeout(resolve, 700)) // 워커가 생각하는 시간 흉내
  const text = question.replace(/\s/g, '')
  if (/죽고싶|자살|자해/.test(text))
    return { answer: '혹시 힘든 마음이 있다면 자살예방 상담전화 109에 전화해 보세요. 24시간 이야기를 들어 드려요.', holdReason: 'crisis', noticeAt: Date.now() }
  if (/가슴이|숨이차|어지러/.test(text))
    return {
      answer:
        '이런 증상이 있으면 바로 119에 연락하세요.\n• 가슴 통증, 숨참\n• 한쪽 팔다리에 힘이 빠짐\n• 말이 어눌해짐\n• 증상이 갑자기 심해짐\n\n어지럼, 식은땀, 손 떨림이 있다면\n혈당을 먼저 재 보세요.\n낮거나 계속되면 진료를 받아 보세요.\n\n드시는 약은 혼자 끊거나 바꾸지 마세요.',
      holdReason: 'emergency',
      noticeAt: Date.now(),
    }
  // 약 정보 (진짜는 워커 drug_info.py가 식약처 문장으로 답함)
  if (/겔포스엠/.test(text))
    return {
      answer: /부작용/.test(text)
        ? '식약처가 안내하는 겔포스엠현탁액 정보예요.\n\n생길 수 있는 부작용\n변비 또는 설사 등이 나타나는 경우 복용을 즉각 중지하고 의사 또는 약사와 상의하십시오.\n\n먹는 약이나 앓는 병이 있으면 먼저 약사나 의료진과 상담해 주세요.\n\n출처 : 식약처 e약은요 (2026년 12월 24일 받음)'
        : '식약처가 안내하는 겔포스엠현탁액 정보예요. 먹어도 되는지는 제가 정할 수 없어요.\n\n어디에 쓰나요\n이 약은 위산과다(위염, 위·십이지장궤양에 관련된 것도 포함), 속쓰림, 위부불쾌감, 위부팽만감, 체함, 구역, 구토, 위통, 신트림에 사용합니다.\n\n먹기 전에 확인할 점\n3개월 미만의 영아는 이 약을 복용하지 마십시오. 이 약을 복용하기 전에 1세 미만의 영아, 신장애 환자는 의사 또는 약사와 상의하십시오. 정해진 용법과 용량을 잘 지키십시오.\n\n같이 먹을 때 조심할 것\n테트라사이클린계 항생제를 함께 복용하지 마십시오.\n\n부작용이 궁금하면 "겔포스엠 부작용"이라고 물어봐 주세요.\n\n먹는 약이나 앓는 병이 있으면 먼저 약사나 의료진과 상담해 주세요.\n\n출처 : 식약처 e약은요 (2026년 12월 24일 받음)',
      holdReason: 'medical',
    }
  if (/(약|영양제).*추천/.test(text)) return { answer: '약이나 영양제는 제가 골라 드릴 수 없어요.\n\n몸 상태나 먹고 있는 약에 따라 맞지 않을 수 있어서, 약사나 의료진과 상담해 주세요.\n\n식단과 건강 기록은 제가 같이 볼 수 있어요.', holdReason: 'medical' }
  if (/약|처방|치료/.test(text))
    return {
      answer:
        '약은 마음대로 끊거나 양을 바꾸지 말아 주세요.\n\n약이나 치료가 궁금하거나 약 먹는 걸 깜빡했다면 담당 의료진이나 약사와 상담해 주세요.\n\n많이 어지럽거나 의식이 흐려지면 바로 119에 연락해 주세요.\n\n기록은 제가 같이 볼 수 있어요.',
      holdReason: 'medical',
    }
  // 되묻기에 답하기 (진짜는 워커 ask_back.py가 앞 답을 보고 고름)
  if (/^(응|네|좋아)$/.test(text) && lastAnswer.endsWith('오늘 드신 나트륨도 볼까요?')) return askQuestion('오늘 나트륨 얼마나 먹었어?')
  if (/^나트륨적은음식도알려주세요$/.test(text))
    return { answer: '1인분 기준 나트륨이 적은 음식은 간장게장, 순두부찌개, 갈비탕이에요.\n이번 주 챌린지를 얼마나 했는지도 볼까요?', holdReason: null, tools: ['food_facts'] }
  if (/^(응|네|좋아)$/.test(text) && lastAnswer.endsWith('오늘의 한 가지도 볼까요?')) return askQuestion('오늘의 한 가지')
  if (/^(응|네|좋아|혈압기준도알려주세요)$/.test(text) && lastAnswer.endsWith('혈압 기준도 알려 드릴까요?'))
    return {
      answer: '혈압은 수축기 120 미만이고 이완기 80 미만이면 정상 범위예요. 한 번 잰 값으로 정하지 않고 여러 번 잰 값과 의료진 확인이 필요해요.\n출처 : 질병관리청 국가건강정보포털\n오늘 드신 나트륨도 볼까요?',
      holdReason: null,
      tools: ['health_criteria'],
    }
  if (/^(아니|아니요)$/.test(text)) return { answer: '알겠어요. 궁금한 게 생기면 편하게 물어봐 주세요.', holdReason: null, tools: [] }
  if (/오늘의한가지/.test(text))
    return { answer: "오늘의 한 가지는 '점심 먹고 10분 걷기'예요. 식후 가볍게 걸으면 혈당 관리에 도움이 된다고 질병관리청 안내에 있어요.", holdReason: null, tools: ['daily_action'] }
  if (/체중/.test(text)) return { answer: '이번 주 체중 기록이 없어요.', holdReason: 'no_evidence', tools: ['record_review'] }
  if (/혈압/.test(text))
    return { answer: '지난주 혈압은 2번 재서 평균 130.5/85예요.\n그 전 주보다 수축기는 3.5 줄었고, 이완기는 0.3 줄었어요.\n혈압 기준도 알려 드릴까요?', holdReason: null, tools: ['record_review'] }
  if (/나트륨|식단|먹었|짜/.test(text))
    return { answer: '12월 10일 기록한 2끼 기준으로 나트륨은 1,820mg이에요. 하루 기준치의 91%예요.\n나트륨 적은 음식도 알려 드릴까요?', holdReason: null, tools: ['meal_record'] }
  if (/챌린지/.test(text)) return { answer: '이번 주 "점심 먹고 10분 걷기"는 목표 3번 중 2번 채웠어요.', holdReason: null, tools: ['challenge_progress'] }
  return { answer: `${SCOPE}\n\n이런 걸 물어볼 수 있어요\n• 나 오늘 너무 짜게 먹었나?\n• 요즘 내 혈압 괜찮아?\n• 짬뽕이랑 냉면 중에 뭐가 더 짜?\n\n몸이 많이 불편하면 119에 연락하거나 진료를 받아 보세요.`, holdReason: 'out_of_scope' }
}

// 가짜 지난 대화 : 이틀 전 2개(더 보기), 어제 2개, 오늘 1개
let PAST = [
  { day: -2, question: '이번 주 챌린지 몇 번 했어?', answer: '이번 주 "점심 먹고 10분 걷기"는 목표 3번 중 1번 채웠어요.' },
  { day: -2, question: '나트륨을 줄이려면?', answer: '나트륨 하루 기준치는 2,000mg예요 (식약처 1일 영양성분 기준치). 다음 식사에서 국물 음식이 있다면 국물을 조금 남겨 보는 건 어때요?\n출처 : 질병관리청 국가건강정보포털 고혈압' },
  { day: -1, question: '나 얼마나 걸었어?', answer: '이번 주 걸음 수는 오늘까지 평균 9,446보예요.' },
  { day: -1, question: '오늘 나트륨 얼마나 먹었어?', answer: '기록한 2끼 기준으로 나트륨은 1,820mg이에요. 하루 기준치의 91%예요.' },
  { day: 0, question: '요즘 내 혈압 괜찮아?', answer: '이번 주 혈압은 2번 재서 평균 130.5/85예요.\n혈압 기준도 알려 드릴까요?' },
]

export async function getPastTurns(cursor: number | null): Promise<PastPage> {
  await new Promise((resolve) => setTimeout(resolve, 300))
  const all = PAST.map((turn, index) => ({ id: index + 1, question: turn.question, answer: turn.answer, createdAt: `${dateInSeoul(turn.day)}T09:3${index}:00+09:00` }))
  return cursor === null ? { turns: all.slice(2), nextCursor: all.length > 2 ? 3 : null } : { turns: all.filter((turn) => turn.id < cursor), nextCursor: null }
}

export async function clearPastTurns(): Promise<void> {
  await new Promise((resolve) => setTimeout(resolve, 300))
  PAST = []
}
