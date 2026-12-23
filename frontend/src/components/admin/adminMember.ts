// 백오피스 회원 현황, 관리자 현황에서 같이 쓰는 글자와 검색 조건 (api.md 14-7 ~ 14-10)
import type { AssignableRole, MemberKind, MemberQuery, RoleChangeReason } from '../../api/admin'
import type { AdminRole } from '../../api/users'

export const ROLE_TEXT: Record<AdminRole, string> = { SUPER_ADMIN: '총괄', ADMIN: '운영', VIEWER: '조회' }

export const roleName = (role: AdminRole | null) => (role ? `${ROLE_TEXT[role]} 관리자` : '일반 회원')

/** 역할을 고를 때 보여 주는 설명 (막는 건 서버, app/dependencies/security.py) */
export const ROLE_CAN: Record<AssignableRole, string> = {
  ADMIN: '팀 테스트 계정의 식단 사진을 보고 정답을 달 수 있어요. 새 음식의 영양 정보도 넣을 수 있어요.',
  VIEWER: '대시보드의 개수만 볼 수 있어요. 사진과 회원 정보는 볼 수 없어요.',
}

export const REASON_TEXT: Record<RoleChangeReason, string> = {
  ASSIGN: '관리자 지정',
  DUTY_CHANGE: '업무 변경',
  REVOKE: '권한 종료',
  DELETION_REQUEST: '계정 삭제 준비',
}

export const MEMBER_STATUS = {
  ACTIVE: { text: '이용 중', className: 'admin-badge--done' },
  DELETION_REQUESTED: { text: '삭제 요청 접수', className: 'admin-badge--warn' },
} as const

const NO_RECORD = '기록 없음'

/** 보는 기기의 시간대와 상관없이 한국 시간으로 */
export const dateText = (iso: string | null) =>
  iso ? new Date(iso).toLocaleDateString('ko-KR', { timeZone: 'Asia/Seoul' }) : NO_RECORD

export const dateTimeText = (iso: string | null) =>
  iso
    ? new Date(iso).toLocaleString('ko-KR', { timeZone: 'Asia/Seoul', dateStyle: 'medium', timeStyle: 'short' })
    : NO_RECORD

export interface MemberForm {
  by: 'nickname' | 'member_id'
  text: string
  from: string
  to: string
  kind: MemberKind
}

export const EMPTY_FORM: MemberForm = { by: 'nickname', text: '', from: '', to: '', kind: 'MEMBER' }

/** 입력한 조건을 14-7, 14-8 요청으로. 잘못 쓴 칸이 있으면 안내 문구 */
export function toQuery(form: MemberForm): { query: MemberQuery } | { problem: string; field: 'text' | 'date' } {
  const query: MemberQuery = { kind: form.kind }
  const text = form.text.trim()
  if (text && form.by === 'member_id') {
    const id = Number(text)
    if (!/^\d+$/.test(text) || !Number.isSafeInteger(id) || id < 1)
      return { problem: '회원 번호는 숫자로 써 주세요.', field: 'text' }
    query.member_id = id
  } else if (text) {
    query.nickname = text
  }
  if (form.from && form.to && form.from > form.to)
    return { problem: '시작 날짜가 끝 날짜보다 늦어요.', field: 'date' }
  if (form.from) query.joined_from = form.from
  if (form.to) query.joined_to = form.to
  return { query }
}
