// frontend/src/pages/TermsPage.tsx
// 약관 전문 화면 /terms/:종류 (12/17). 로그인 없이도 열림. 마이 화면 링크와 주소 공유용
// 가입 화면에서는 입력값이 날아가지 않게 같은 글을 TermsModal로 띄움

import { Navigate, useNavigate, useParams } from 'react-router-dom'
import { agreementOfSlug } from '../auth/termsRoute'
import { TERMS_TEXT } from '../auth/termsText'
import TermDocumentView from '../components/auth/TermDocumentView'
import TopBar from '../components/common/TopBar'
import { hasPreviousEntry } from '../navigation/historyState'
import '../components/auth/auth.css'

export default function TermsPage() {
  const { kind } = useParams()
  const navigate = useNavigate()
  const agreement = agreementOfSlug(kind)
  if (!agreement) return <Navigate to="/" replace />
  // 링크를 바로 열었으면 뒤로 갈 곳이 없어서 시작 화면으로 (시작 화면은 로그인했으면 홈으로 보냄)
  const back = () => (hasPreviousEntry(window.history.state) ? navigate(-1) : navigate('/'))
  return (
    <div className="terms-screen">
      <TopBar title={TERMS_TEXT[agreement].title} onBack={back} />
      <div className="terms-screen__body">
        <TermDocumentView doc={TERMS_TEXT[agreement]} />
      </div>
    </div>
  )
}
