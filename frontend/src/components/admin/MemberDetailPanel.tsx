// 회원 상세 (api.md 14-9). 넓은 화면은 목록 옆, 폰은 화면 전체. 부모가 key로 회원마다 새로 그려서 이전 회원 정보가 남지 않음
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import type { MemberDetail } from '../../api/admin'
import { adminApi } from '../../api/adminApi'
import Button from '../common/Button'
import { dateTimeText, MEMBER_STATUS } from './adminMember'
import { useAdminError } from './useAdminError'

interface Props {
  /** 주소에 적힌 번호 그대로 */
  id: string
  onClose: () => void
}

export default function MemberDetailPanel({ id, onClose }: Props) {
  const isValidId = /^[1-9]\d*$/.test(id)
  const [member, setMember] = useState<MemberDetail | null>(null)
  const [error, setError] = useState<string | null>(isValidId ? null : '계정을 찾을 수 없어요.')
  const [attempt, setAttempt] = useState(0)
  const toMessage = useAdminError()
  const titleRef = useRef<HTMLHeadingElement>(null)

  useEffect(() => titleRef.current?.focus({ preventScroll: true }), [])

  useEffect(() => {
    if (!isValidId) return
    let ignore = false
    adminApi.getMember(Number(id)).then(
      (data) => {
        if (!ignore) setMember(data)
      },
      (err: unknown) => {
        if (!ignore) setError(toMessage(err, '회원 정보를 불러오지 못했어요.'))
      },
    )
    return () => {
      ignore = true
    }
  }, [id, isValidId, attempt, toMessage])

  const status = member && MEMBER_STATUS[member.status]

  return (
    <section className="admin-card admin-member" aria-labelledby="member-title">
      <h2 id="member-title" className="admin-card__title" ref={titleRef} tabIndex={-1}>
        회원 상세
      </h2>
      {!member && !error && (
        <p className="meal-status" role="status">
          불러오고 있어요.
        </p>
      )}
      {error && (
        <>
          <p className="meal-status meal-status--error" role="alert">
            {error}
          </p>
          {isValidId && (
            <Button
              variant="secondary"
              fullWidth
              onClick={() => {
                setError(null)
                setAttempt((n) => n + 1)
              }}
            >
              다시 시도
            </Button>
          )}
        </>
      )}
      {member && status && (
        <>
          <h3 className="admin-member__section">계정</h3>
          <dl className="admin-card__facts">
            <dt>회원 번호</dt>
            <dd>{member.id}</dd>
            <dt>닉네임</dt>
            <dd>{member.nickname}</dd>
            <dt>이메일</dt>
            <dd>{member.email}</dd>
            <dt>구분</dt>
            <dd>{member.kind === 'TEST' ? '팀 테스트' : '일반 회원'}</dd>
            <dt>상태</dt>
            <dd>
              <span className={`admin-badge ${status.className}`}>{status.text}</span>
            </dd>
          </dl>
          <h3 className="admin-member__section">이용 정보 (한국 시간)</h3>
          <dl className="admin-card__facts">
            <dt>가입</dt>
            <dd>{dateTimeText(member.created_at)}</dd>
            <dt>마지막 로그인</dt>
            <dd>{dateTimeText(member.last_login)}</dd>
          </dl>
          <h3 className="admin-member__section">알림</h3>
          <dl className="admin-card__facts">
            <dt>앱 알림 설정</dt>
            <dd>{member.notifications_enabled ? '하나 이상 켜짐' : '모두 꺼짐'}</dd>
            <dt>푸시 받을 기기</dt>
            <dd>{member.has_push_subscription ? '등록됨' : '등록 안 됨'}</dd>
          </dl>
          {member.deletion_request_id !== null && (
            <Link
              className="ui-btn ui-btn--primary ui-btn--full"
              to={`/admin/deletions#deletion-${member.deletion_request_id}`}
            >
              삭제 요청 보기
            </Link>
          )}
          {member.deletion_request_id === null && (
            <Link className="ui-btn ui-btn--primary ui-btn--full" to="/admin/managers" state={{ assignId: member.id }}>
              관리자로 지정하기
            </Link>
          )}
        </>
      )}
      <Button variant="secondary" fullWidth onClick={onClose}>
        닫기
      </Button>
    </section>
  )
}
