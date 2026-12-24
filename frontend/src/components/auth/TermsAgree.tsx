// frontend/src/components/auth/TermsAgree.tsx
// 약관 5종 체크 묶음 + "보기" 전문 모달. 가입(S-03)과 재동의 화면이 같이 씀

import { useLocation, useNavigate } from 'react-router-dom'
import type { Agreement } from '../../api/auth'
import { TERMS, agreeAll } from '../../auth/terms'
import Checkbox from '../common/Checkbox'
import TermsModal from './TermsModal'
import './auth.css'

interface Props {
  id: string // "전체 동의" 체크박스 id. 빠진 동의가 있으면 화면이 여기로 포커스를 옮김
  agreed: Record<Agreement, boolean>
  onChange: (next: Record<Agreement, boolean>) => void
  error?: string
}

export default function TermsAgree({ id, agreed, onChange, error }: Props) {
  const navigate = useNavigate()
  const location = useLocation()
  // 열린 약관을 방문 기록에 둠 : 휴대폰 뒤로 가기를 누르면 화면을 나가지 않고 약관만 닫힘 (12/21 QA 02번)
  const openTerm = TERMS.find((t) => t.key === (location.state as { term?: unknown } | null)?.term)?.key ?? null
  const allAgreed = TERMS.every((t) => agreed[t.key]) // "전체 동의"는 선택까지

  return (
    <>
      <div className="auth__terms">
        <Checkbox id={id} strong checked={allAgreed} onChange={() => onChange(agreeAll(!allAgreed))}>
          전체 동의
        </Checkbox>
        <hr />
        {TERMS.map((t) => (
          <div key={t.key}>
            <div className="auth__term">
              <Checkbox checked={agreed[t.key]} onChange={() => onChange({ ...agreed, [t.key]: !agreed[t.key] })}>
                {t.label}
              </Checkbox>
              <button
                type="button"
                className="auth__view"
                aria-haspopup="dialog"
                aria-label={`${t.label} 전문 보기`}
                // 지금 주소를 통째로 넘김 : '.'만 넘기면 초대 메일 링크의 #t=토큰이 사라짐
                onClick={() => navigate(location, { state: { ...location.state, term: t.key }, preventScrollReset: true })}
              >
                보기
              </button>
            </div>
          </div>
        ))}
        {error && <p className="auth__hint is-error" role="alert">{error}</p>}
      </div>
      {/* 전문은 다른 화면으로 넘어가지 않고 모달로 : 넘어가면 입력한 값이 날아감 (12/17) */}
      {openTerm && <TermsModal agreement={openTerm} onClose={() => navigate(-1)} />}
    </>
  )
}
