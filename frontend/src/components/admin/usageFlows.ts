// 백오피스 이용 현황에 보여 줄 흐름과 비율 (api.md 14-0 usage, 14-15). 순서는 서버 services/usage.py FLOWS와 같음
import type { UsageStep, UsageSummary } from '../../api/admin'

const FLOWS: { title: string; steps: [UsageStep, string][] }[] = [
  {
    title: '챌린지',
    steps: [
      ['CHALLENGE_TAB_OPENED', '챌린지 탭 열기'], // 탭에서 습관을 누르면 아래 두 단계가 같이 세어져서, 목록만 보고 나간 사람은 여기서 보임 (#643 성은 리뷰)
      ['CHALLENGE_OPENED', '만들기 화면 열기'],
      ['CHALLENGE_HABIT_PICKED', '습관 고르기'],
      ['CHALLENGE_CREATED', '만들기 완료'],
    ],
  },
  { title: '챗봇', steps: [['CHAT_OPENED', '챗봇 열기'], ['CHAT_ASKED', '질문 보내기']] },
  { title: '가입 설문', steps: [['SURVEY_OPENED', '설문 열기'], ['SURVEY_COMPLETED', '설문 완료']] },
]

/** '2026-12-18' → '12월 18일' */
export function dayText(date: string): string {
  const [, month, day] = date.split('-').map(Number)
  return `${month}월 ${day}일`
}

export type UsageFlow = ReturnType<typeof usageFlows>[number]

/** percent : 첫 단계를 한 사람 중 이 단계까지 온 사람. 첫 단계가 0명이면 0 */
export function usageFlows(steps: UsageSummary['steps']) {
  return FLOWS.map((flow) => {
    const first = steps[flow.steps[0][0]].member_count
    return {
      title: flow.title,
      steps: flow.steps.map(([step, label]) => {
        const { member_count: members, use_count: uses } = steps[step]
        return { step, label, members, uses, percent: first ? Math.round((members / first) * 100) : 0 }
      }),
    }
  })
}
