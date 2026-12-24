// frontend/src/components/survey/SurveyEditList.tsx
// 마이 "건강 설문 수정" (/survey/edit, 12/24) : 답을 한 화면에 보여 주고, 누른 줄만 펼쳐서 고침
//  - 보기를 고르면 줄이 닫힘. 새로 답할 문항이 생겼으면 그 줄이 이어서 열림 (SurveyPage pickInList)
import { useEffect, useRef } from 'react'
import { editGroups } from '../../survey/editList'
import { validateAnswers } from '../../survey/payload'
import { answerText } from '../../survey/profileSummary'
import type { AnswerValue, Gender, SurveyAnswers, SurveyDefinition } from '../../survey/types'
import { questionText } from '../../survey/visibleQuestions'
import Button from '../common/Button'
import NumberAnswer from './NumberAnswer'
import OptionList from './OptionList'
import './survey.css'

interface Props {
  def: SurveyDefinition
  answers: SurveyAnswers
  gender: Gender
  /** 펼친 문항. 없으면 '' */
  openField: string
  isChanged: boolean
  submitting: boolean
  error?: string
  onOpen: (field: string) => void
  onChange: (field: string, value: AnswerValue | undefined) => void
  onPick: (field: string, value: AnswerValue) => void
  onSave: () => void
}

export default function SurveyEditList({ def, answers, gender, openField, isChanged, submitting, error, onOpen, onChange, onPick, onSave }: Props) {
  const errors = new Map(validateAnswers(def, answers, gender).map((e) => [e.field, e.message]))

  // 줄이 저절로 닫히거나 다음 줄이 열리면 누른 보기가 사라지므로, 그 줄의 버튼으로 포커스를 옮김
  const lastOpen = useRef(openField)
  useEffect(() => {
    if (lastOpen.current === openField) return
    const row = document.getElementById(`survey-edit-${openField || lastOpen.current}`)
    row?.focus({ preventScroll: true })
    if (openField) row?.parentElement?.scrollIntoView({ block: 'nearest' })
    lastOpen.current = openField
  }, [openField])

  return (
    <>
      <p className="survey-help survey-edit__intro">고칠 줄을 누르고, 다 고치면 저장해 주세요.</p>
      {editGroups(def, answers, gender).map((group) => (
        <section key={group.title} className="survey-edit__group" aria-label={group.title}>
          <h2>{group.title}</h2>
          <ul>
            {group.rows.map(({ question, name }) => {
              const { field } = question
              const isOpen = field === openField
              const isEmpty = answers[field] === undefined || answers[field] === null
              const problem = errors.get(field)
              const title = questionText(question, gender)
              return (
                <li key={field}>
                  <button id={`survey-edit-${field}`} type="button" className="survey-edit__row" aria-expanded={isOpen}
                    disabled={submitting} onClick={() => onOpen(isOpen ? '' : field)}>
                    <span>{name}</span>
                    <strong data-error={Boolean(problem)}>
                      {problem ? (isEmpty ? '답해 주세요' : '다시 확인해 주세요') : answerText(question, answers[field] ?? undefined)}
                    </strong>
                  </button>
                  {isOpen && (
                    <div className="survey-edit__panel" inert={submitting}>{/* 저장 중에 바꾼 답은 이미 보낸 요청에 안 들어감 */}
                      <p id={`survey-edit-title-${field}`} className="survey-edit__question">{title}</p>
                      {question.help && <p className="survey-help">{question.help}</p>}
                      {question.type === 'NUMBER' ? (
                        <NumberAnswer question={question} labelText={title} value={answers[field]}
                          onChange={(value) => onChange(field, value)} error={isEmpty ? undefined : problem}
                          onEnter={() => { if (!problem) onOpen('') }} enterKeyHint="done" />
                      ) : (
                        <OptionList labelledBy={`survey-edit-title-${field}`} options={question.options ?? []} value={answers[field]}
                          onChange={(value) => onChange(field, value)} onPick={(value) => onPick(field, value)} className="weekly-options" />
                      )}
                    </div>
                  )}
                </li>
              )
            })}
          </ul>
        </section>
      ))}
      <div className="survey-edit__save">
        <p role="status">{errors.size > 0 ? `확인할 답이 ${errors.size}개 있어요.` : ''}</p>
        {error && <p className="survey-error" role="alert">{error}</p>}
        <Button fullWidth disabled={!isChanged} loading={submitting} onClick={onSave}>
          {submitting ? '저장하고 있어요' : '저장'}
        </Button>
      </div>
    </>
  )
}
