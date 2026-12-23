// frontend/src/components/common/AccountDeletionRequest.tsx
// 마이 계정 카드와 재동의 화면의 "계정 삭제 요청" (12/22, api.md 2-9). 바로 지우지 않고 팀에 알림만 감. 지우는 건 운영진 (operations.md 1절)

import { useState } from 'react'
import { ApiError } from '../../api/client'
import { requestAccountDeletion } from '../../api/users'
import { DELETION_CONTACT } from '../../auth/termsText'
import { useConfirm } from './useConfirm'

type Result = { isSent: boolean; text: string }

const SENT_TEXT = '삭제 요청을 받았어요. 운영진이 확인해서 지운 뒤 가입한 이메일로 알려 드려요. 마음이 바뀌면 아래 주소로 바로 알려 주세요.'
const MAIL_SUBJECT = 'Pair n Care 계정 삭제 요청'

export default function AccountDeletionRequest() {
  const [ask, confirmDialog] = useConfirm()
  const [sending, setSending] = useState(false)
  const [result, setResult] = useState<Result | null>(null)

  async function handleRequest() {
    const ok = await ask({
      message: '계정 삭제를 요청할까요? 운영진이 확인한 뒤 계정과 건강 기록을 지워요. 지운 기록은 되돌릴 수 없어요.',
      confirmLabel: '요청하기',
    })
    if (!ok) return
    setSending(true)
    setResult(null)
    try {
      await requestAccountDeletion()
      setResult({ isSent: true, text: SENT_TEXT })
    } catch (err) {
      const reason = err instanceof ApiError ? err.message : '요청을 보내지 못했어요. 잠시 뒤 다시 시도해 주세요.'
      setResult({ isSent: false, text: `${reason} 계속 안 되면 아래 주소로 가입한 이메일을 알려 주세요.` })
    } finally {
      setSending(false)
    }
  }

  return (
    <div className="my-deletion">
      {!result?.isSent && (
        <button type="button" className="my-deletion__button" disabled={sending} onClick={() => void handleRequest()}>
          {sending ? '요청을 보내고 있어요' : '계정 삭제 요청'}
        </button>
      )}
      {/* status 문단은 항상 두고 글자만 바꿈 (VoiceOver, MyPage 데이터 활용과 같음) */}
      <p className={`home-live ${result && !result.isSent ? 'ui-field__note is-error' : 'home-muted'}`} role="status">
        {result?.text ?? ''}
      </p>
      {result && (
        // 메일 앱이 없는 기기에서도 옮겨 적을 수 있게 주소를 그대로 보여 줌
        <a href={`mailto:${DELETION_CONTACT}?subject=${encodeURIComponent(MAIL_SUBJECT)}`}>{DELETION_CONTACT}</a>
      )}
      {confirmDialog}
    </div>
  )
}
