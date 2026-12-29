// frontend/src/survey/autoAdvance.ts
// 보기 하나 고르는 문항은 누르면 다음 문항으로 자동으로 넘어감 (12/4 성은 님 제안)
//  - 다음 문항은 다음 버튼과 같은 nextQuestion (건너뛰기 규칙 그대로, 고른 답을 반영해서 계산)
//  - 마지막 문항은 넘기지 않음 (자동 제출 없음, 완료 버튼으로)
//  - 고른 답에 오류가 있으면 넘기지 않음
//  - 이전, 다음 버튼은 그대로라 잘못 눌러도 이전으로 돌아가 고칠 수 있음
import { nextQuestion } from './navigation'
import { validateAnswers } from './payload'
import type { AnswerValue, Gender, SurveyAnswers, SurveyDefinition } from './types'
import { pruneHiddenAnswers } from './visibleQuestions'

/** 고른 보기가 잠깐 보이게 기다리는 시간 (바로 넘기면 뭘 골랐는지 못 봄) */
export const AUTO_ADVANCE_DELAY_MS = 300

/** field에 value를 고른 뒤 자동으로 넘어갈 문항 field. 넘기지 않으면 null */
export function autoAdvanceTarget(
  def: SurveyDefinition,
  answers: SurveyAnswers,
  field: string,
  value: AnswerValue,
  gender?: Gender,
): string | null {
  const picked = pruneHiddenAnswers(def, { ...answers, [field]: value }, gender)
  if (validateAnswers(def, picked, gender).some((error) => error.field === field)) return null
  return nextQuestion(def, picked, field, gender)?.field ?? null
}
