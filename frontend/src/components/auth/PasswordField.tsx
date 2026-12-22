// frontend/src/components/auth/PasswordField.tsx
// 보기 버튼이 붙은 비밀번호 칸 (비밀번호 찾기, 변경). isNew면 규칙을 처음부터 아래에 보여 줌

import { useState } from 'react'
import Input from '../common/Input'
import PasswordToggle from '../common/PasswordToggle'
import { PASSWORD_HINT } from '../../auth/passwordRule'

interface Props {
  id: string
  label: string
  value: string
  onChange: (value: string) => void
  error?: string
  isNew?: boolean
}

export default function PasswordField({ id, label, value, onChange, error, isNew = false }: Props) {
  const [shown, setShown] = useState(false)
  return (
    <Input
      id={id}
      label={label}
      type={shown ? 'text' : 'password'}
      autoComplete={isNew ? 'new-password' : 'current-password'}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      hint={isNew ? PASSWORD_HINT : undefined}
      error={error}
      trailing={<PasswordToggle shown={shown} onToggle={() => setShown((v) => !v)} />}
    />
  )
}
