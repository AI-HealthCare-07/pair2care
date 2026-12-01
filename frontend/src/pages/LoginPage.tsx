// frontend/src/pages/LoginPage.tsx
// S-04 로그인 (Figma M14). 실패하면 비밀번호 아래 주의 문구, 성공하면 설문 여부에 따라 S-06 또는 홈

import { useState, type FormEvent } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import AuthLayout from '../components/auth/AuthLayout'
import Button from '../components/common/Button'
import Input from '../components/common/Input'
import { login } from '../api/auth'
import { ApiError } from '../api/client'
import { afterLoginPath, fromState } from '../auth/redirect'
import { useAuth } from '../auth/useAuth'

export default function LoginPage() {
  const navigate = useNavigate()
  const location = useLocation()
  const { reload } = useAuth()
  const [forgotOpen, setForgotOpen] = useState(false)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [alert, setAlert] = useState<string[] | null>(null) // 오류 문구 줄들
  const [loading, setLoading] = useState(false)

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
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
      setAlert(toAlert(err))
    } finally {
      setLoading(false)
    }
  }

  return (
    <AuthLayout
      title="로그인"
      greeting={['다시 만나서 반가워요 👋', '오늘 습관도 이어가 볼까요?']}
      onSubmit={handleSubmit}
      actions={
        <>
          <Button type="submit" fullWidth loading={loading}>
            {loading ? '로그인하고 있어요' : '로그인'}
          </Button>
          <div className="auth__links auth__links--spread">
            {/* 비밀번호 찾기(S-05, P2) 화면이 생기기 전까지는 404 대신 준비 중 안내 */}
            <button type="button" className="auth__link-button" aria-expanded={forgotOpen} onClick={() => setForgotOpen(true)}>
              비밀번호를 잊으셨나요?
            </button>
            <span aria-hidden="true">·</span>
            <Link to="/signup">회원가입</Link>
          </div>
          {forgotOpen && (
            <p className="auth__note" role="status">
              비밀번호 찾기는 준비 중이에요. 운영진에게 문의해 주세요.
            </p>
          )}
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
        onChange={(e) => setEmail(e.target.value)}
      />
      <Input
        label="비밀번호"
        type={showPassword ? 'text' : 'password'}
        name="password"
        autoComplete="current-password"
        placeholder="비밀번호 입력"
        value={password}
        onChange={(e) => setPassword(e.target.value)}
        trailing={
          <button
            type="button"
            className="ui-field__toggle"
            aria-pressed={showPassword}
            aria-label={showPassword ? '비밀번호 숨기기' : '비밀번호 보기'}
            onClick={() => setShowPassword((v) => !v)}
          >
            <EyeIcon off={!showPassword} />
          </button>
        }
      />
      {alert && (
        <p className="auth__alert" role="alert">
          ⚠️ {alert[0]}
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
    if (err.status === 429) return [err.message] // "로그인을 5번 틀려서 10분 뒤에 다시 시도할 수 있어요."
    if (err.status === 422) return ['이메일 형식과 비밀번호(8자 이상)를 확인해 주세요.']
  }
  return ['로그인하지 못했어요. 잠시 후 다시 시도해 주세요.']
}

/** 비밀번호 보기 버튼 아이콘 (Feather eye / eye-off). 지금 상태를 보여 줌: 숨김이면 사선 눈, 보이면 눈 */
function EyeIcon({ off }: { off: boolean }) {
  return (
    <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {off ? (
        <>
          <path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24" />
          <line x1="1" y1="1" x2="23" y2="23" />
        </>
      ) : (
        <>
          <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z" />
          <circle cx="12" cy="12" r="3" />
        </>
      )}
    </svg>
  )
}
