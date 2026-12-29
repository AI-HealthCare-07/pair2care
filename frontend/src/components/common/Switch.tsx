// frontend/src/components/common/Switch.tsx
// 켜고 끄는 설정용 토글 : 누르면 바로 저장되는 것만 (마이 알림, 리마인더, 데이터 활용). 동의를 모아 제출하는 화면은 Checkbox
// 진짜 <input type="checkbox">라 키보드로 되고, role="switch"라 화면 읽기는 "켬, 끔"으로 읽음

import type { InputHTMLAttributes, ReactNode, Ref } from 'react'
import './common.css'

interface Props extends Omit<InputHTMLAttributes<HTMLInputElement>, 'type' | 'role'> {
  children: ReactNode // 왼쪽 글자(라벨)
  ref?: Ref<HTMLInputElement>
}

export default function Switch({ children, ...rest }: Props) {
  return (
    <label className="ui-switch">
      <span className="ui-check__label">{children}</span>
      <input type="checkbox" role="switch" className="ui-check__input" {...rest} />
      <span className="ui-switch__track" aria-hidden="true" />
    </label>
  )
}
