// frontend/src/components/common/Input.tsx
// 글자 입력창: 위에 라벨, 아래에 안내(hint) 또는 오류(error). Figma 컴포넌트 시트 "Input" 기준.
// hideLabel: 질문 제목이 이미 화면에 있어서 라벨을 또 보여 줄 필요가 없을 때 (스크린리더는 라벨을 읽음, common.css .ui-visually-hidden)
// trailing: 입력칸 오른쪽 안에 붙는 버튼 (예: 비밀번호 보기)

import { useId, type InputHTMLAttributes, type ReactNode } from 'react'
import './common.css'

interface Props extends InputHTMLAttributes<HTMLInputElement> {
  label: string
  hint?: string
  error?: string
  hideLabel?: boolean
  trailing?: ReactNode
}

export default function Input({ label, hint, error, hideLabel = false, trailing, id: idProp, className, ...rest }: Props) {
  const autoId = useId()
  const id = idProp ?? autoId
  const noteId = `${id}-note`
  const note = error ?? hint

  return (
    <div className={['ui-field', className].filter(Boolean).join(' ')}>
      <label className={`ui-field__label${hideLabel ? ' ui-visually-hidden' : ''}`} htmlFor={id}>
        {label}
      </label>
      <div className="ui-field__control">
        <input
          id={id}
          className={`ui-field__input${error ? ' has-error' : ''}${trailing ? ' has-trailing' : ''}`}
          aria-invalid={error ? true : undefined}
          aria-describedby={note ? noteId : undefined}
          {...rest}
        />
        {trailing && <div className="ui-field__trailing">{trailing}</div>}
      </div>
      {note && (
        <p id={noteId} className={`ui-field__note${error ? ' is-error' : ''}`} role={error ? 'alert' : undefined}>
          {note}
        </p>
      )}
    </div>
  )
}
