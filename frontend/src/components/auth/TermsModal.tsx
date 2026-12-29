// frontend/src/components/auth/TermsModal.tsx
// 가입 화면 "보기"에서 약관 전문을 위에 띄움. 다른 화면으로 넘어가면 입력한 이메일, 비밀번호가 날아가서 모달로 (12/17)
//  - <dialog>.showModal() : 맨 위 층에 떠서 z-index가 필요 없고, 포커스가 안에 갇히고 Esc로 닫힘
//  - 닫을 땐 close()를 먼저 불러야 브라우저가 "보기" 버튼으로 포커스를 돌려줌

import { useLayoutEffect, useRef } from 'react'
import type { Agreement } from '../../api/auth'
import { TERMS_TEXT } from '../../auth/termsText'
import Button from '../common/Button'
import TermDocumentView from './TermDocumentView'
import './auth.css'

export default function TermsModal({ agreement, onClose }: { agreement: Agreement; onClose: () => void }) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const doc = TERMS_TEXT[agreement]

  // 화면에서 사라지기 직전에도 close() : 뒤로 가기로 닫혀도 "보기" 버튼으로 포커스가 돌아감 (layout effect라야 떼기 전에 불림)
  useLayoutEffect(() => {
    const dialog = dialogRef.current
    if (dialog && !dialog.open) dialog.showModal()
    return () => dialog?.close()
  }, [])

  const close = () => {
    dialogRef.current?.close()
    onClose()
  }

  return (
    <dialog
      ref={dialogRef}
      className="terms-modal"
      aria-labelledby="terms-modal-title"
      onCancel={(event) => {
        event.preventDefault()
        close()
      }}
    >
      <h2 id="terms-modal-title" className="terms-modal__title">
        {doc.title}
      </h2>
      {/* 열면 브라우저가 이 본문으로 포커스를 옮김 : 긴 글이라 방향키로 바로 스크롤되고 화면 낭독기도 처음부터 읽음 */}
      <div className="terms-modal__body" tabIndex={0} aria-label={`${doc.title} 전문`}>
        <TermDocumentView doc={doc} />
      </div>
      <Button fullWidth onClick={close}>
        닫기
      </Button>
    </dialog>
  )
}
