// frontend/src/pages/TermsPage.tsx
// 약관 전문 화면 /terms/:종류 (12/17)와 개인정보 처리방침 /terms/privacy-policy (12/29). 로그인 없이도 열림. 마이 화면 링크와 주소 공유용
// 가입 화면에서는 입력값이 날아가지 않게 같은 글을 TermsModal로 띄움

import { Navigate, useNavigate, useParams } from 'react-router-dom'
import { PRIVACY_POLICY } from '../auth/privacyPolicy'
import { agreementOfSlug, PRIVACY_POLICY_SLUG } from '../auth/termsRoute'
import { TERMS_TEXT, type TermDocument } from '../auth/termsText'
import TermDocumentView from '../components/auth/TermDocumentView'
import TopBar from '../components/common/TopBar'
import { hasPreviousEntry } from '../navigation/historyState'
import '../components/auth/auth.css'

function documentOfSlug(slug: string | undefined): TermDocument | undefined {
  if (slug === PRIVACY_POLICY_SLUG) return PRIVACY_POLICY
  const agreement = agreementOfSlug(slug)
  return agreement && TERMS_TEXT[agreement]
}

export default function TermsPage() {
  const { kind } = useParams()
  const navigate = useNavigate()
  const doc = documentOfSlug(kind)
  if (!doc) return <Navigate to="/" replace />
  // 링크를 바로 열었으면 뒤로 갈 곳이 없어서 시작 화면으로 (시작 화면은 로그인했으면 홈으로 보냄)
  const back = () => (hasPreviousEntry(window.history.state) ? navigate(-1) : navigate('/'))
  return (
    <div className="terms-screen">
      <TopBar title={doc.title} onBack={back} />
      <div className="terms-screen__body">
        <TermDocumentView doc={doc} />
      </div>
    </div>
  )
}
