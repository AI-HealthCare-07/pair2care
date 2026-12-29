// frontend/src/pages/PasswordResetPage.tsx
// S-05 비밀번호 찾기 (Figma M15, M16, api.md 2-7). 이메일 → 메일로 온 6자리 번호와 새 비밀번호 → 끝
// 링크가 아니라 번호라서 아이폰 홈 화면 앱에서도 앱을 나가지 않고 끝남 (11/19 결정)

import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import AuthLayout from '../components/auth/AuthLayout'
import PasswordField from '../components/auth/PasswordField'
import Button from '../components/common/Button'
import Input from '../components/common/Input'
import { AlertIcon } from '../components/common/UiIcons'
import { confirmPasswordReset, requestPasswordReset } from '../api/auth'
import { ApiError } from '../api/client'
import { EMAIL_RULE } from '../auth/emailRule'
import { PASSWORD_HINT, PASSWORD_RULE } from '../auth/passwordRule'

type Step = 'email' | 'code' | 'done'
type Errors = { email?: string; code?: string; password?: string }

const GREETING: Record<Step, [string, string]> = {
  email: ['비밀번호를', '잊으셨나요?'],
  code: ['메일로 받은', '인증번호를 입력해 주세요'],
  done: ['비밀번호를', '바꿨어요'],
}
const FAILED_TEXT = '처리하지 못했어요. 잠시 후 다시 시도해 주세요.'

export default function PasswordResetPage() {
  const navigate = useNavigate()
  const [step, setStep] = useState<Step>('email')
  const [email, setEmail] = useState('')
  const [code, setCode] = useState('')
  const [password, setPassword] = useState('')
  const [errors, setErrors] = useState<Errors>({})
  const [alert, setAlert] = useState<string | null>(null)
  const [notice, setNotice] = useState('')
  const [loading, setLoading] = useState(false)

  async function run(action: () => Promise<void>) {
    setLoading(true)
    setAlert(null)
    setNotice('')
    try {
      await action()
    } catch (err) {
      // 403 번호 틀림, 410 만료, 429 너무 자주나 5번 틀림은 서버 문구가 다음에 할 일까지 알려 줌
      const isGuided = err instanceof ApiError && [403, 410, 429].includes(err.status)
      setAlert(isGuided ? err.message : FAILED_TEXT)
    } finally {
      setLoading(false)
    }
  }

  function sendCode(sentNotice: string) {
    return run(async () => {
      await requestPasswordReset(email.trim())
      setCode('')
      setNotice(sentNotice)
      setStep('code')
    })
  }

  function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (step === 'done') return navigate('/login', { replace: true })
    if (step === 'email') {
      const isValid = EMAIL_RULE.test(email.trim())
      setErrors(isValid ? {} : { email: '이메일 형식을 확인해 주세요.' })
      if (isValid) void sendCode('')
      else focusField('reset-email')
      return
    }
    const found: Errors = {
      code: code.length === 6 ? undefined : '6자리 숫자를 입력해 주세요.',
      password: PASSWORD_RULE.test(password) ? undefined : PASSWORD_HINT,
    }
    setErrors(found)
    if (found.code || found.password) return focusField(found.code ? 'reset-code' : 'reset-password')
    void run(async () => {
      await confirmPasswordReset(email.trim(), code, password)
      setStep('done')
    })
  }

  return (
    <AuthLayout
      title="비밀번호 찾기"
      greeting={GREETING[step]}
      onBack={() => (step === 'code' ? backToEmail() : navigate('/login'))}
      onSubmit={handleSubmit}
      actions={
        <>
          {alert && (
            <p className="auth__alert" role="alert">
              <AlertIcon size={16} className="ui-icon--inline" />
              {alert}
            </p>
          )}
          <p className="auth__note" role="status">
            {notice}
          </p>
          <Button type="submit" fullWidth loading={loading}>
            {step === 'email' ? '인증번호 받기' : step === 'code' ? '비밀번호 바꾸기' : '로그인하기'}
          </Button>
          {step === 'email' && (
            <div className="auth__links">
              <Link to="/login">로그인으로 돌아가기</Link>
            </div>
          )}
          {step === 'code' && (
            <Button variant="ghost" fullWidth disabled={loading} onClick={() => void sendCode('번호를 다시 보냈어요. 새 번호를 입력해 주세요.')}>
              번호 다시 받기
            </Button>
          )}
        </>
      }
    >
      {step === 'email' && (
        <Input
          id="reset-email"
          label="가입한 이메일"
          type="email"
          name="email"
          autoComplete="email"
          inputMode="email"
          placeholder="example@email.com"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          error={errors.email}
        />
      )}
      {step === 'code' && (
        <>
          <p className="auth__hint">
            {email.trim()}
            <br />
            가입된 이메일이면 인증번호가 가요.
            <br />
            번호는 10분 동안 쓸 수 있어요.
            <br />
            메일이 안 보이면 스팸함도 확인해 주세요.
          </p>
          <Input
            id="reset-code"
            label="인증번호 6자리"
            name="code"
            autoComplete="one-time-code"
            inputMode="numeric"
            placeholder="123456"
            value={code}
            // 메일에서 붙여넣을 때 섞인 빈칸은 빼고 숫자 6개만
            onChange={(e) => setCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
            error={errors.code}
          />
          <PasswordField id="reset-password" label="새 비밀번호" isNew value={password} onChange={setPassword} error={errors.password} />
        </>
      )}
      {step === 'done' && (
        <p className="auth__hint">
          로그인돼 있던 기기는 모두 로그아웃됐어요.
          <br />
          새 비밀번호로 로그인해 주세요.
        </p>
      )}
    </AuthLayout>
  )

  function backToEmail() {
    setStep('email')
    setAlert(null)
    setNotice('')
    setErrors({})
  }
}

/** 오류 문구를 그린 뒤에 그 칸으로 포커스 (가입 화면과 같음) */
function focusField(id: string) {
  requestAnimationFrame(() => document.getElementById(id)?.focus())
}
