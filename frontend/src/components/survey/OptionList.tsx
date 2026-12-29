// frontend/src/components/survey/OptionList.tsx
// 보기 목록 (가로 꽉 찬 알약, 선택하면 연한 파랑). 하나만 고르는 radiogroup.
// 키보드: Tab은 선택된 보기(없으면 첫 보기)로, 방향키(↑↓←→)·Home·End로 옮기면 바로 선택됨 (WAI-ARIA 라디오 그룹)
// onPick : 누르거나(클릭, Enter, Space) 했을 때만 부름. 방향키로 옮길 때는 안 부름 (자동 넘김이 다른 보기 고르기를 막지 않게)

import type { KeyboardEvent } from 'react'
import Chip from '../common/Chip'
import { moveRadioFocus } from '../common/radioKeys'
import type { AnswerValue, QuestionOption } from '../../survey/types'
import './survey.css'

interface Props {
  /** 질문 제목 요소의 id (그룹 이름으로 읽힘) */
  labelledBy: string
  options: QuestionOption[]
  value: AnswerValue | null | undefined
  onChange: (value: AnswerValue) => void
  /** 보기를 눌렀을 때 (방향키 이동은 제외). 설문 자동 넘김용 */
  onPick?: (value: AnswerValue) => void
  /** 보기 줄 모양을 바꿀 때 (주간 기록: 짧은 보기를 가로로 줄바꿈) */
  className?: string
}

export default function OptionList({ labelledBy, options, value, onChange, onPick, className }: Props) {
  const selectedIndex = options.findIndex((o) => o.value === value)
  const tabbableIndex = selectedIndex >= 0 ? selectedIndex : 0

  function handleKeyDown(e: KeyboardEvent<HTMLDivElement>) {
    const next = moveRadioFocus(e)
    if (next !== null) onChange(options[next].value)
  }

  return (
    <div className={className ? `survey-options ${className}` : 'survey-options'} role="radiogroup" aria-labelledby={labelledBy} onKeyDown={handleKeyDown}>
      {options.map((option, i) => (
        <Chip
          key={String(option.value)}
          mode="radio"
          className="survey-option"
          selected={option.value === value}
          tabIndex={i === tabbableIndex ? 0 : -1}
          onClick={() => {
            onChange(option.value)
            onPick?.(option.value)
          }}
        >
          {option.label}
        </Chip>
      ))}
    </div>
  )
}
