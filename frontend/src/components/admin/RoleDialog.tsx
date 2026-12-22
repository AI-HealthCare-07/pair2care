// 관리자 지정, 변경, 회수 창 (api.md 14-11). 대상과 바뀌는 권한을 보여 주고 총괄 비밀번호를 받아 저장
// 비밀번호는 이 창의 메모리에만 있고, 보낼 때마다 지움. 결과를 모르면 다시 보내지 않고 목록을 확인하게 함
import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from 'react'
import { RoleChangeError, type AssignableRole, type RoleChangeReason } from '../../api/admin'
import { adminApi } from '../../api/adminApi'
import type { AdminRole } from '../../api/users'
import Button from '../common/Button'
import Checkbox from '../common/Checkbox'
import Chip from '../common/Chip'
import Input from '../common/Input'
import PasswordToggle from '../common/PasswordToggle'
import { REASON_TEXT, ROLE_CAN, ROLE_TEXT, roleName } from './adminMember'
import { useAdminError } from './useAdminError'

export interface RoleTarget {
  id: number
  nickname: string
  email: string
  role: AdminRole | null
  version: number
  deletionId: number | null
}

export type RoleDialogMode =
  | { kind: 'assign'; memberId?: number }
  | { kind: 'change'; target: RoleTarget }
  | { kind: 'revoke'; target: RoleTarget }

interface Props {
  mode: RoleDialogMode
  onClose: () => void
  onDone: (target: RoleTarget, newRole: AssignableRole | null) => void
  /** 목록이 옛 상태일 수 있을 때 (충돌, 결과를 모름) */
  onStale: () => void
}

const TITLE = { assign: '관리자 지정', change: '역할 변경', revoke: '관리자 권한 회수' }
const UNKNOWN_TEXT = '바뀌었는지 확인하지 못했어요. 목록과 변경 이력을 확인한 뒤 다시 해 주세요.'
const PENDING_TEXT = '삭제 요청이 있어요. 관리자 권한을 새로 지정하거나 변경할 수 없어요.'

export default function RoleDialog({ mode, onClose, onDone, onStale }: Props) {
  const [target, setTarget] = useState<RoleTarget | null>(mode.kind === 'assign' ? null : mode.target)
  const [role, setRole] = useState<AssignableRole | null>(
    mode.kind === 'change' ? (mode.target.role === 'ADMIN' ? 'VIEWER' : 'ADMIN') : null,
  )
  const [reason, setReason] = useState<RoleChangeReason>(
    mode.kind === 'assign'
      ? 'ASSIGN'
      : mode.kind === 'change'
        ? 'DUTY_CHANGE'
        : mode.target.deletionId
          ? 'DELETION_REQUEST'
          : 'REVOKE',
  )
  const [isVerified, setIsVerified] = useState(false)
  const [password, setPassword] = useState('')
  const [isShown, setIsShown] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [isOver, setIsOver] = useState(false) // 이 창에서는 더 할 수 없음 (닫기만)
  const [lockedUntil, setLockedUntil] = useState(0)
  const dialogRef = useRef<HTMLDialogElement>(null)
  const passwordId = useId()
  const titleId = useId()
  const toMessage = useAdminError()

  useEffect(() => {
    const dialog = dialogRef.current
    if (dialog && !dialog.open) dialog.showModal()
  }, [])

  // 잠금이 풀리는 시각이 되면 다시 누를 수 있게
  useEffect(() => {
    if (!lockedUntil) return
    const timer = window.setTimeout(() => {
      setLockedUntil(0)
      setError(null)
    }, lockedUntil - Date.now())
    return () => window.clearTimeout(timer)
  }, [lockedUntil])

  // close()를 먼저 불러야 연 버튼으로 초점이 돌아감 (useConfirm과 같음)
  function close() {
    if (busy) return
    dialogRef.current?.close()
    onClose()
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!target || busy) return
    setBusy(true)
    setError(null)
    setPassword('')
    try {
      await adminApi.changeAdminRole(target.id, {
        new_role: role,
        expected_role: target.role,
        expected_version: target.version,
        reason_code: reason,
        current_password: password,
      })
      dialogRef.current?.close()
      onDone(target, role)
      return
    } catch (err) {
      if (!(err instanceof RoleChangeError) || err.status >= 500) {
        setError(UNKNOWN_TEXT)
        setIsOver(true)
        onStale()
      } else if (err.code === 'REAUTH_FAILED') {
        setError(err.message)
      } else if (err.code === 'REAUTH_LOCKED') {
        const until = Date.now() + err.retryAfter * 1000
        const at = new Date(until).toLocaleTimeString('ko-KR', { hour: 'numeric', minute: '2-digit' })
        setLockedUntil(until)
        setError(`비밀번호를 5번 틀렸어요. ${at} 뒤에 다시 할 수 있어요.`)
      } else {
        const message = toMessage(err, UNKNOWN_TEXT) // 총괄이 아니게 됐으면 대시보드로 나감
        if (message === null) return
        setError(message)
        setIsOver(true)
        onStale()
      }
    }
    setBusy(false)
  }

  const isReady = target !== null && (mode.kind !== 'assign' || (role !== null && isVerified))

  return (
    <dialog
      ref={dialogRef}
      className="ui-confirm admin-dialog"
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault()
        close()
      }}
    >
      <h2 id={titleId} className="admin-card__title">
        {TITLE[mode.kind]}
      </h2>
      {mode.kind === 'assign' && !target && <MemberLookup initialId={mode.memberId} onFound={setTarget} />}
      {target && (
        <dl className="admin-card__facts">
          <dt>회원 번호</dt>
          <dd>{target.id}</dd>
          <dt>닉네임</dt>
          <dd>{target.nickname}</dd>
          <dt>이메일</dt>
          <dd>{target.email}</dd>
          {mode.kind !== 'assign' && (
            <>
              <dt>역할</dt>
              <dd>
                {roleName(target.role)}에서 {roleName(role)}
                {role ? '로' : '으로'}
              </dd>
            </>
          )}
        </dl>
      )}
      {target && (
        <form className="admin-dialog__form" onSubmit={(event) => void submit(event)}>
          <fieldset className="admin-fieldset" disabled={busy || isOver}>
            {mode.kind === 'assign' && (
              <div className="admin-card__quick" role="radiogroup" aria-label="줄 역할">
                {(['ADMIN', 'VIEWER'] as const).map((value) => (
                  <Chip
                    key={value}
                    mode="radio"
                    className="admin-chip"
                    selected={role === value}
                    onClick={() => setRole(value)}
                  >
                    {ROLE_TEXT[value]}
                  </Chip>
                ))}
              </div>
            )}
            {role && <p className="admin-dialog__text">{ROLE_CAN[role]}</p>}
            {mode.kind === 'revoke' && (
              <>
                <p className="admin-dialog__text">관리자 권한을 회수해요. 회원 계정과 기록은 그대로 남아요.</p>
                <div className="admin-card__quick" role="radiogroup" aria-label="회수하는 이유">
                  {(['REVOKE', 'DELETION_REQUEST'] as const).map((value) => (
                    <Chip
                      key={value}
                      mode="radio"
                      className="admin-chip"
                      selected={reason === value}
                      onClick={() => setReason(value)}
                    >
                      {REASON_TEXT[value]}
                    </Chip>
                  ))}
                </div>
              </>
            )}
            {mode.kind !== 'revoke' && <p className="admin-dialog__text">이력에 남는 이유 : {REASON_TEXT[reason]}</p>}
            {mode.kind === 'assign' && (
              <Checkbox checked={isVerified} onChange={(event) => setIsVerified(event.target.checked)}>
                팀에서 따로 확인한 사람의 회원 번호가 맞아요
              </Checkbox>
            )}
            <Input
              id={passwordId}
              label="내 비밀번호"
              type={isShown ? 'text' : 'password'}
              autoComplete="current-password"
              maxLength={128}
              value={password}
              disabled={lockedUntil > 0}
              trailing={<PasswordToggle shown={isShown} onToggle={() => setIsShown(!isShown)} />}
              onChange={(event) => setPassword(event.target.value)}
            />
          </fieldset>
          {error && (
            <p className="meal-status meal-status--error admin-dialog__text" role="alert">
              {error}
            </p>
          )}
          <div className="ui-confirm__actions">
            <Button variant="secondary" type="button" onClick={close} disabled={busy}>
              {isOver ? '닫기' : '취소'}
            </Button>
            <Button type="submit" loading={busy} disabled={!isReady || !password || isOver || lockedUntil > 0}>
              {mode.kind === 'revoke' ? '회수하기' : mode.kind === 'change' ? '변경하기' : '지정하기'}
            </Button>
          </div>
        </form>
      )}
      {!target && (
        <Button variant="secondary" fullWidth onClick={close}>
          취소
        </Button>
      )}
    </dialog>
  )
}

/** 지정할 회원을 번호로 찾음. 이미 관리자거나 탈퇴한 번호는 서버가 404 */
function MemberLookup({ initialId, onFound }: { initialId?: number; onFound: (target: RoleTarget) => void }) {
  const [text, setText] = useState(initialId ? String(initialId) : '')
  const [busy, setBusy] = useState(initialId !== undefined)
  const [error, setError] = useState<string | null>(null)
  const toMessage = useAdminError()

  const find = useCallback(
    (id: number) =>
      adminApi.getMember(id).then(
        (member) => {
          setBusy(false)
          if (member.deletion_request_id !== null) setError(PENDING_TEXT)
          else
            onFound({
              id: member.id,
              nickname: member.nickname,
              email: member.email,
              role: null,
              version: member.role_version,
              deletionId: null,
            })
        },
        (err: unknown) => {
          setBusy(false)
          setError(toMessage(err, '회원 정보를 불러오지 못했어요.'))
        },
      ),
    [onFound, toMessage],
  )

  useEffect(() => {
    if (initialId) void find(initialId) // 회원 상세에서 왔으면 바로 찾음
  }, [initialId, find])

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!/^[1-9]\d*$/.test(text.trim())) {
      setError('회원 번호는 숫자로 써 주세요.')
      return
    }
    setBusy(true)
    setError(null)
    void find(Number(text))
  }

  return (
    <form className="admin-dialog__form" onSubmit={submit} noValidate>
      <Input
        label="회원 번호"
        inputMode="numeric"
        autoComplete="off"
        maxLength={15}
        value={text}
        hint="가입을 마친 일반 회원만 지정할 수 있어요."
        error={error ?? undefined}
        onChange={(event) => {
          setText(event.target.value)
          setError(null)
        }}
      />
      <Button type="submit" fullWidth loading={busy}>
        {busy ? '찾고 있어요' : '회원 찾기'}
      </Button>
    </form>
  )
}
