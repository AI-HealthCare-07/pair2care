import { describe, expect, it } from 'vitest'
import { SURVEY_DEFINITION_ONBOARDING as def } from './definition'
import { editGroups, hasChanges, nextOpenField } from './editList'
import { validateAnswers } from './payload'
import type { Question, SurveyAnswers } from './types'
import { pruneHiddenAnswers } from './visibleQuestions'

const answers: SurveyAnswers = {
  height_cm: 170, weight_kg: 68, father_diabetes_history: 0, mother_diabetes_history: 0, sibling_diabetes_history: 8,
  father_hypertension_history: 0, mother_hypertension_history: 0, alcohol_ever: 1, smoking_lifetime: 3,
  heated_tobacco: 8, liquid_ecig: 8, is_hypertension_diagnosed: false, is_diabetes_diagnosed: false,
}
const names = (current: SurveyAnswers, title: string) =>
  editGroups(def, current, 'MALE').find((group) => group.title === title)?.rows.map((row) => row.name)

describe('editGroups (한 화면에서 고치기)', () => {
  it('지금 답에 해당하는 줄만 보이고, 답을 바꾸면 새 줄이 생김', () => {
    expect(names(answers, '음주')).toEqual(['마셔 본 적'])
    const drinks = pruneHiddenAnswers(def, { ...answers, alcohol_ever: 2 }, 'MALE')
    expect(names(drinks, '음주')).toEqual(['마셔 본 적', '마시는 횟수', '한 번에 마시는 양', '많이 마시는 날'])
    expect(validateAnswers(def, drinks, 'MALE')[0].field).toBe('alcohol_frequency')   // 이 줄이 이어서 열림
  })

  it('내 성별에 묻지 않는 문항은 빼고, 묶음에 없는 새 문항은 그 밖의 질문에 보여 줌', () => {
    expect(names(answers, '진단받은 병')).toEqual(['고혈압 진단', '당뇨 진단'])
    const added: Question = { no: 22, field: 'new_question', text: '새 질문인가요?', type: 'BOOLEAN', options: [] }
    const groups = editGroups({ ...def, questions: [...def.questions, added] }, answers, 'MALE')
    expect(groups.at(-1)).toEqual({ title: '그 밖의 질문', rows: [{ question: added, name: '새 질문인가요?' }] })
  })
})

it('nextOpenField : 고치면서 생긴 줄을 차례로 열고, 처음부터 비어 있던 줄은 열지 않음', () => {
  const next = (before: SurveyAnswers, change: SurveyAnswers) =>
    nextOpenField(def, before, pruneHiddenAnswers(def, { ...before, ...change }, 'MALE'), 'MALE')
  const old = { ...answers, father_diabetes_history: undefined }   // 설문 버전이 바뀌어 비어 있는 문항
  expect(next(old, { alcohol_ever: 2 })).toBe('alcohol_frequency')
  expect(next(old, { alcohol_ever: 2, alcohol_frequency: 4 })).toBe('alcohol_amount')
  expect(next(old, { is_diabetes_diagnosed: true })).not.toBe('father_diabetes_history')
  expect(next(answers, { mother_diabetes_history: 1 })).toBe('')
})

it('hasChanges : 비워 둔 답은 그대로로 보고, 바꾸면 true', () => {
  expect(hasChanges(def, answers, { ...answers, waist_cm: undefined })).toBe(false)
  expect(hasChanges(def, answers, { ...answers, weight_kg: 67 })).toBe(true)
})
