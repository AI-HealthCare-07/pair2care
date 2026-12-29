// frontend/src/pages/PasswordChangePage.tsx
// 마이에서 들어오는 비밀번호 변경 (api.md 2-5, 하단 탭 없음)

import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import AuthLayout from '../components/auth/AuthLayout'
import PasswordField from '../components/auth/PasswordField'
import Button from '../components/common/Button'
import { AlertIcon } from '../components/common/UiIcons'
import { ApiError } from '../api/client'
import { changePassword } from '../api/users'
import { PASSWORD_HINT, PASSWORD_RULE } from '../auth/passwordRule'

type Errors = { current?: string; next?: string }

export default function PasswordChangePage() {
  const navigate = useNavigate()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [errors, setErrors] = useState<Errors>({})
  const [alert, setAlert] = useState<string | null>(null)
  const [isDone, setIsDone] = useState(false)
  const [loading, setLoading] = useState(false)

  function showErrors(found: Errors) {
    setErrors(found)
    const id = found.current ? 'current-password' : 'next-password'
    requestAnimationFrame(() => document.getElementById(id)?.focus())
  }

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (isDone) return navigate('/my', { replace: true })
    const found: Errors = {
      current: current ? undefined : '현재 비밀번호를 입력해 주세요.',
      next: PASSWORD_RULE.test(next) ? undefined : PASSWORD_HINT,
    }
    if (found.current || found.next) return showErrors(found)
    setErrors({})
    setAlert(null)
    setLoading(true)
    try {
      await changePassword(current, next)
      setIsDone(true)
    } catch (err) {
      if (err instanceof ApiError && [403, 429].includes(err.status)) showErrors({ current: err.message })
      else setAlert('비밀번호를 바꾸지 못했어요. 잠시 후 다시 시도해 주세요.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <AuthLayout
      title="비밀번호 변경"
      greeting={isDone ? ['비밀번호를', '바꿨어요'] : ['새 비밀번호를', '정해 주세요']}
      onBack={() => navigate('/my')}
      onSubmit={(e) => void handleSubmit(e)}
      actions={
        <>
          {alert && (
            <p className="auth__alert" role="alert">
              <AlertIcon size={16} className="ui-icon--inline" />
              {alert}
            </p>
          )}
          <Button type="submit" fullWidth loading={loading}>
            {isDone ? '마이로 돌아가기' : loading ? '바꾸고 있어요' : '비밀번호 바꾸기'}
          </Button>
        </>
      }
    >
      {isDone ? (
        <p className="auth__hint">
          다른 기기에서는 모두 로그아웃됐어요.
          <br />
          그 기기에서는 새 비밀번호로 다시 로그인해 주세요.
        </p>
      ) : (
        <>
          <PasswordField id="current-password" label="현재 비밀번호" value={current} onChange={setCurrent} error={errors.current} />
          <PasswordField id="next-password" label="새 비밀번호" isNew value={next} onChange={setNext} error={errors.next} />
          <p className="auth__hint">바꾸면 다른 기기에서는 로그아웃돼요.</p>
        </>
      )}
    </AuthLayout>
  )
}
