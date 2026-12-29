// frontend/src/survey/editList.ts
// 마이 "건강 설문 수정" 한 화면 목록 (12/24). 지금 답 기준으로 보일 문항을 마이의 설문 답변 보기와 같은 묶음으로 나눔
import { validateAnswers } from './payload'
import { ANSWER_GROUPS } from './profileSummary'
import type { Gender, Question, SurveyAnswers, SurveyDefinition } from './types'
import { computeVisibility } from './visibleQuestions'

export interface EditGroup {
  title: string
  rows: { question: Question; name: string }[]
}

/** 묶음에 없는 문항(서버가 새로 넣은 것)도 "그 밖의 질문"에 보여 줌. 안 보이면 답을 못 해 저장이 막힘 */
export function editGroups(def: SurveyDefinition, answers: SurveyAnswers, gender: Gender): EditGroup[] {
  const left = new Map(computeVisibility(def, answers, gender).visible.map((q) => [q.field, q]))
  const groups = ANSWER_GROUPS.map(({ title, fields }) => ({
    title,
    rows: fields.flatMap(([field, name]) => {
      const question = left.get(field)
      left.delete(field)
      return question ? [{ question, name }] : []
    }),
  }))
  const others = [...left.values()].map((question) => ({ question, name: question.text }))
  return [...groups, { title: '그 밖의 질문', rows: others }].filter(({ rows }) => rows.length > 0)
}

/** 고른 뒤 이어서 열 줄. 이번에 고치면서 생긴 문항만 엶. 처음부터 비어 있던 문항(설문 버전이 바뀐 경우)은 저장 줄의 "확인할 답"으로만 알림 */
export function nextOpenField(def: SurveyDefinition, before: SurveyAnswers, picked: SurveyAnswers, gender: Gender): string {
  const known = new Set(validateAnswers(def, before, gender).map(({ field }) => field))
  return validateAnswers(def, picked, gender).find(({ field }) => !known.has(field))?.field ?? ''
}

/** 미리 채운 답에서 바뀐 것이 있는지. 안 답함(undefined)과 비움(null)은 같게 봄 */
export function hasChanges(def: SurveyDefinition, before: SurveyAnswers, after: SurveyAnswers): boolean {
  return def.questions.some(({ field }) => (before[field] ?? null) !== (after[field] ?? null))
}
