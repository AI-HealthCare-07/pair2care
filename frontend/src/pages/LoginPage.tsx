// frontend/src/pages/LoginPage.tsx
// S-04 로그인 (Figma M14). 실패하면 비밀번호 아래 주의 문구, 성공하면 설문 여부에 따라 S-06 또는 홈

import { useEffect, useState, type FormEvent } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import AuthLayout from '../components/auth/AuthLayout'
import Button from '../components/common/Button'
import Input from '../components/common/Input'
import PasswordToggle from '../components/common/PasswordToggle'
import { login } from '../api/auth'
import { ApiError } from '../api/client'
import { createLock, leftText, secondsLeft, type LoginLock } from '../auth/loginLock'
import { afterLoginPath, fromState } from '../auth/redirect'
import { useAuth } from '../auth/useAuth'
import { AlertIcon } from '../components/common/UiIcons'

export default function LoginPage() {
  const navigate = useNavigate()
  const location = useLocation()
  const { reload } = useAuth()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [alert, setAlert] = useState<string[] | null>(null) // 오류 문구 줄들
  const [loading, setLoading] = useState(false)
  const [lock, setLock] = useState<LoginLock | null>(null) // 5번 틀려서 잠긴 이메일
  const [now, setNow] = useState(0)
  const waiting = secondsLeft(lock, email, now)

  // 잠겨 있는 동안만 1초마다 다시 그림
  useEffect(() => {
    if (!lock) return
    const timer = setInterval(() => {
      setNow(Date.now())
      if (Date.now() >= lock.until) setLock(null)
    }, 1000)
    return () => clearInterval(timer)
  }, [lock])

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (waiting > 0) return
    if (!email.trim() || !password) {
      setAlert(['이메일과 비밀번호를 입력해 주세요.'])
      return
    }
    setLoading(true)
    setAlert(null)
    try {
      const result = await login(email.trim(), password)
      await reload()
      navigate(afterLoginPath(fromState(location.state), result.has_health_profile), { replace: true }) // 보려던 화면이 있으면 거기로
    } catch (err) {
      if (err instanceof ApiError && err.status === 429 && err.retryAfter) {
        const lockedAt = Date.now() // 두 번 읽으면 처음에 1초 길게 보일 수 있음
        setNow(lockedAt)
        setLock(createLock(email, err.retryAfter, lockedAt))
      } else setAlert(toAlert(err))
    } finally {
      setLoading(false)
    }
  }

  return (
    <AuthLayout
      title="로그인"
      greeting={['다시 만나서 반가워요', '오늘 습관도 이어가 볼까요?']}
      onSubmit={handleSubmit}
      actions={
        <>
          <Button type="submit" fullWidth loading={loading} disabled={waiting > 0}>
            {loading ? '로그인하고 있어요' : '로그인'}
          </Button>
          <div className="auth__links auth__links--spread">
            <Link to="/password-reset">비밀번호를 잊으셨나요?</Link>
            <span aria-hidden="true">|</span>
            <Link to="/signup">회원가입</Link>
          </div>
        </>
      }
    >
      <Input
        label="이메일"
        type="email"
        name="email"
        autoComplete="email"
        inputMode="email"
        placeholder="example@email.com"
        value={email}
        onChange={(e) => {
          setEmail(e.target.value)
          setAlert(null) // 실패 횟수는 이메일마다라 앞 이메일의 문구를 남기지 않음
        }}
      />
      <Input
        label="비밀번호"
        type={showPassword ? 'text' : 'password'}
        name="password"
        autoComplete="current-password"
        placeholder="비밀번호 입력"
        value={password}
        onChange={(e) => setPassword(e.target.value)}
        trailing={<PasswordToggle shown={showPassword} onToggle={() => setShowPassword((v) => !v)} />}
      />
      {waiting > 0 && (
        <div>
          <p className="auth__alert" role="alert">
            <AlertIcon size={16} className="ui-icon--inline" />
            로그인을 5번 틀려서 잠시 잠갔어요.
          </p>
          {/* 1초마다 바뀌는 글이라 role="alert" 밖에 둠 : 화면 낭독기가 매초 읽지 않게 */}
          <p className="auth__note">
            <b>{leftText(waiting)}</b> 뒤에 다시 할 수 있어요.
            <br />
            비밀번호를 새로 만들면 바로 로그인할 수 있어요.
          </p>
        </div>
      )}
      {waiting === 0 && alert && (
        <p className="auth__alert" role="alert">
          <AlertIcon size={16} className="ui-icon--inline" />
          {alert[0]}
          {alert[1] && (
            <>
              <br />
              {alert[1]}
            </>
          )}
        </p>
      )}
    </AuthLayout>
  )
}

/** 서버 오류를 화면 문구로. 401 문구에 몇 번째 실패인지 들어 있고(예: (2/5회)), 아래에 잠금 규칙을 같이 알려 줌 (S-04) */
function toAlert(err: unknown): string[] {
  if (err instanceof ApiError) {
    if (err.status === 401) return [err.message, '(5회 틀리면 10분 잠금)']
    if (err.status === 429) return [err.message] // nginx 요청 횟수 제한. 5번 틀린 잠금은 위에서 타이머로
    if (err.status === 422) return ['이메일 형식과 비밀번호(8자 이상)를 확인해 주세요.']
  }
  return ['로그인하지 못했어요. 잠시 후 다시 시도해 주세요.']
}
