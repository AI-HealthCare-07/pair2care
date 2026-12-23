// frontend/src/components/admin/DeletionRequestCard.tsx
// 계정 삭제 요청 한 줄 : 누가 언제 요청했는지와 처리 버튼 (api.md 14-5, 14-6)
import { useState } from 'react'
import type { DeletionRequest } from '../../api/admin'
import { adminApi } from '../../api/adminApi'
import { MealApiError } from '../../api/meals'
import Button from '../common/Button'
import { useConfirm } from '../common/useConfirm'

interface Props {
  item: DeletionRequest
  /** 처리한 뒤나 실패한 뒤 목록을 다시 읽음 (실패해도 계정은 이미 지워졌을 수 있음) */
  onChanged: () => Promise<void>
}

const STATUS = {
  REQUESTED: { text: '처리 전', className: 'admin-badge--warn' },
  INCOMPLETE: { text: '덜 끝남', className: 'admin-badge--warn' },
  MAIL_CHECK: { text: '메일 확인 필요', className: 'admin-badge--warn' },
  DONE: { text: '처리 완료', className: 'admin-badge--done' },
} as const

const time = (iso: string) =>
  new Date(iso).toLocaleString('ko-KR', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' })

export default function DeletionRequestCard({ item, onChanged }: Props) {
  const [ask, confirmDialog] = useConfirm()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const status = STATUS[item.status]

  async function process() {
    if (item.status === 'REQUESTED') {
      const ok = await ask({
        message: `${item.user_id}번 회원의 계정을 지울까요? 건강 기록과 식단 사진까지 모두 지워지고 되돌릴 수 없어요. 끝나면 가입한 이메일로 알려요.`,
        confirmLabel: '지우기',
      })
      if (!ok) return
    }
    await run(() => adminApi.processDeletionRequest(item.id))
  }

  async function resolveMail(wasSent: boolean) {
    const ok = await ask(
      wasSent
        ? {
            message: '보낸편지함에 메일이 있었나요? 처리 완료로 바꾸면 받는 주소를 지워서 다시 보낼 수 없어요.',
            confirmLabel: '완료로 바꾸기',
          }
        : {
            message: '완료 메일을 다시 보낼까요? 이미 간 메일이면 같은 메일을 두 번 받게 돼요.',
            confirmLabel: '다시 보내기',
          },
    )
    if (ok) await run(() => adminApi.resolveMailCheck(item.id, wasSent))
  }

  async function run(call: () => Promise<unknown>) {
    setBusy(true)
    setError(null)
    try {
      await call()
    } catch (err) {
      setError(err instanceof MealApiError ? err.message : '처리하지 못했어요. 다시 시도해 주세요.')
    }
    await onChanged()
    setBusy(false)
  }

  return (
    <article id={`deletion-${item.id}`} tabIndex={-1} className="admin-deletion">
      <div className="admin-food__head">
        <h3 className="admin-card__title">{item.user_id}번 회원</h3>
        <span className={`admin-badge ${status.className}`}>{status.text}</span>
      </div>
      <dl className="admin-card__facts">
        {item.masked_email && (
          <>
            <dt>이메일</dt>
            <dd>{item.masked_email}</dd>
          </>
        )}
        <dt>요청</dt>
        <dd>{time(item.requested_at)}</dd>
        {item.erased_at && (
          <>
            <dt>삭제</dt>
            <dd>{time(item.erased_at)}</dd>
          </>
        )}
      </dl>
      {item.status === 'INCOMPLETE' && !error && (
        <p className="meal-status">계정은 지웠어요. 사진 삭제나 완료 메일이 남아 있어요.</p>
      )}
      {item.status === 'MAIL_CHECK' && (
        <p className="meal-status">
          계정과 사진은 지웠는데 완료 메일이 갔는지 알 수 없어요.
          <br />
          팀 Gmail 보낸편지함에서 "계정 삭제를 마쳤어요" 메일을 찾아보고 골라 주세요.
        </p>
      )}
      {/* 처리는 됐는데 응답만 못 받은 경우 : 다시 읽어 완료면 앞의 오류는 안 보임 */}
      {error && item.status !== 'DONE' && (
        <p className="meal-status meal-status--error" role="alert">
          {error}
        </p>
      )}
      {(item.status === 'REQUESTED' || item.status === 'INCOMPLETE') && (
        <Button
          variant="secondary"
          className={`admin-deletion__action${item.status === 'REQUESTED' ? ' is-danger' : ''}`}
          loading={busy}
          onClick={() => void process()}
        >
          {busy ? '처리하고 있어요' : item.status === 'REQUESTED' ? '계정 삭제' : '남은 처리 마치기'}
        </Button>
      )}
      {item.status === 'MAIL_CHECK' && (
        <div className="admin-deletion__mail">
          <Button variant="secondary" disabled={busy} onClick={() => void resolveMail(true)}>
            메일이 갔어요
          </Button>
          <Button variant="secondary" disabled={busy} onClick={() => void resolveMail(false)}>
            {busy ? '처리하고 있어요' : '안 갔어요, 다시 보내기'}
          </Button>
        </div>
      )}
      {confirmDialog}
    </article>
  )
}
