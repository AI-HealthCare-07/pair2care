// frontend/src/challenges/indexLink.ts
// 챌린지와 관리 지수의 연결을 보여 주는 문구와 계산 : S-15 "관리 지수와 이어지는 점", 이번 주 설문 안내, S-09 "그동안 한 챌린지"
// 12/8 멘토링 : 챌린지를 하면 관리 지수가 왜, 어떻게 바뀌는지 연결고리가 안 보인다는 의견
//  - 관리 지수는 설문 답으로만 바뀜. 체크해서 지수가 바뀐다거나 챌린지 덕분이라는 말은 쓰지 않음 (REQ-NFR-003)
import type { Challenge, ChallengeCategory } from '../api/challenges'
import { INDEX_NAME } from '../prediction/labels'
import { showsSourceNotice, type PredictionView } from '../prediction/view'

/** S-15 상세에 늘 보이는, 습관마다 관리 지수와 이어지는 점 (docs/prediction-pipeline.md "기본 습관 7종이 닿는 입력"과 같은 기준) */
export const INDEX_LINK_TEXT: Record<ChallengeCategory, string> = {
  LESS_ALCOHOL: `술 마시는 횟수는 ${INDEX_NAME}를 계산할 때 쓰는 설문 답이에요`,
  NO_SMOKING: `담배를 피우는지는 ${INDEX_NAME}를 계산할 때 쓰는 설문 답이에요`,
  WEIGHT: `체중은 ${INDEX_NAME}를 계산할 때 쓰는 설문 답이에요`,
  WALK: `걷기는 바로 계산에 들어가지 않지만, 체중이 달라지면 ${INDEX_NAME}와 이어져요`,
  EXERCISE: `운동은 바로 계산에 들어가지 않지만, 체중이 달라지면 ${INDEX_NAME}와 이어져요`,
  WATER: `물 마시기는 ${INDEX_NAME} 계산에는 들어가지 않아요. 생활 습관으로 꾸준히 이어 가 보세요`,
  STRETCH: `스트레칭은 ${INDEX_NAME} 계산에는 들어가지 않아요. 생활 습관으로 꾸준히 이어 가 보세요`,
}

// 관리 지수를 다시 계산할 때 쓰는 답만 말함 (물, 걷기는 계산에 안 들어감. 기록 탭 WeeklySurveyCard와 같은 말)
export const SURVEY_OFFER = `몸무게, 음주, 흡연이 달라졌다면 이번 주 설문에 답해 보세요. ${INDEX_NAME}를 다시 계산해 드려요`
export const SURVEY_DONE_NOTE = '이번 주 설문은 이미 마쳤어요. 몸무게, 음주, 흡연이 달라지면 다음 주 설문에서 알려 주세요'

const MAX_DONE = 3 // 결과 화면이 길어지지 않게

const totalOf = (challenge: Challenge): number => challenge.total_checked ?? challenge.this_week.checked

/** S-09 "그동안 한 챌린지" : 한 번이라도 체크한 진행 중 챌린지. 이번 주에 많이 한 것 먼저 */
export function doneChallenges(challenges: Challenge[]): Challenge[] {
  return challenges
    .filter((challenge) => totalOf(challenge) > 0)
    .sort((a, b) => b.this_week.checked - a.this_week.checked || totalOf(b) - totalOf(a))
    .slice(0, MAX_DONE)
}

/** S-09에 넘길 챌린지 : 관리 지수 결과가 하나도 없으면(두 질환 다 관리 중) 지수 이야기가 맞지 않아서 뺌 */
export const challengesForResult = (view: PredictionView, challenges: Challenge[]): Challenge[] =>
  showsSourceNotice(view) ? challenges : []

export const doneText = (challenge: Challenge): string =>
  `이번 주 ${challenge.this_week.checked}/${challenge.this_week.target}회, 지금까지 ${totalOf(challenge)}번`
