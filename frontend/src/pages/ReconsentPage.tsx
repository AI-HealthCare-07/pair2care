// frontend/src/pages/ReconsentPage.tsx
// 약관이 바뀐 뒤 처음 들어온 회원에게 다시 동의받는 화면 (api.md 2-6). 주소가 따로 없고 RequireAuth가 가려던 화면 대신 보여 줌
//  - 동의하면 가려던 화면이 그대로 열림 (초대 링크도)
//  - 동의하지 않는 사람은 로그아웃하거나 계정 삭제를 요청할 수 있음

import { useState, type FormEvent } from 'react'
import { saveReconsent } from '../api/consents'
import { hasServerDetail } from '../api/client'
import { agreeAll, hasRequired } from '../auth/terms'
import { TERMS_CHANGES } from '../auth/termsText'
import { useAuth } from '../auth/useAuth'
import { useLogout } from '../auth/useLogout'
import AuthLayout from '../components/auth/AuthLayout'
import TermsAgree from '../components/auth/TermsAgree'
import AccountDeletionRequest from '../components/common/AccountDeletionRequest'
import Button from '../components/common/Button'
import { AlertIcon } from '../components/common/UiIcons'
import '../components/home/home.css' // 계정 삭제 요청 버튼 모양 (마이와 같이 씀)

const TERMS_ID = 'reconsent-terms'

export default function ReconsentPage() {
  const { reload } = useAuth()
  const { loggingOut, handleLogout } = useLogout()
  const [agreed, setAgreed] = useState(agreeAll(false)) // 선택 동의도 꺼진 채로 다시 물음 (식단 사진이 새로 들어가서, api.md 2-6)
  const [error, setError] = useState<string | undefined>()
  const [alert, setAlert] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    setAlert(null)
    if (!hasRequired(agreed)) {
      setError('필수 약관에 모두 동의해 주세요.')
      document.getElementById(TERMS_ID)?.focus()
      return
    }
    setSaving(true)
    try {
      await saveReconsent(agreed)
      await reload() // 가드가 새 상태를 보고 가려던 화면을 엶
      window.scrollTo(0, 0) // 주소가 안 바뀌어 스크롤이 그대로라, 열린 화면을 맨 위부터 보이게
    } catch (err) {
      setAlert(hasServerDetail(err) ? err.message : '저장하지 못했어요. 잠시 후 다시 시도해 주세요.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <AuthLayout
      title="약관 동의"
      greeting={['약관이 바뀌었어요', '한 번 더 확인해 주세요']}
      onBack={null}
      onSubmit={handleSubmit}
      actions={
        <>
          {alert && (
            <p className="auth__alert" role="alert">
              <AlertIcon size={16} className="ui-icon--inline" />
              {alert}
            </p>
          )}
          <Button type="submit" fullWidth loading={saving} disabled={loggingOut}>
            {saving ? '저장하고 있어요' : '동의하고 계속하기'}
          </Button>
          <Button variant="secondary" fullWidth loading={loggingOut} disabled={saving} onClick={() => void handleLogout()}>
            로그아웃
          </Button>
        </>
      }
    >
      <section className="auth__group" aria-labelledby="reconsent-changes">
        <h3 id="reconsent-changes" className="auth__legend">
          달라진 점
        </h3>
        <ul className="auth__changes">
          {TERMS_CHANGES.map((change) => (
            <li key={change}>{change}</li>
          ))}
        </ul>
      </section>
      <TermsAgree
        id={TERMS_ID}
        agreed={agreed}
        error={error}
        onChange={(next) => {
          setAgreed(next)
          setError(undefined)
        }}
      />
      <p className="auth__hint">선택 항목은 전에 켜 두셨어도 다시 골라 주세요. 체크하지 않으면 꺼지고, 마이에서 언제든 바꿀 수 있어요.</p>
      <div>
        <p className="auth__hint">동의하지 않으면 로그아웃하거나 계정 삭제를 요청할 수 있어요.</p>
        <AccountDeletionRequest />
      </div>
    </AuthLayout>
  )
}
