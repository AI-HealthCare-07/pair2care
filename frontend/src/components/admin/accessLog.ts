// 운영진 접속기록에서 쓰는 글자와 조건 (api.md 14-13)
import type { AccessLogQuery, AdminAction } from '../../api/admin'

export const ACTION_TEXT: Record<AdminAction, string> = {
  GET_SUMMARY: '대시보드 조회',
  GET_USAGE: '이용 현황 조회',
  LIST_MEALS: '라벨링 사진 조회',
  PUT_MEAL_LABEL: '사진 정답 저장',
  LIST_FOOD_CANDIDATES: '새 음식 후보 조회',
  PUT_FOOD_CANDIDATE: '음식 영양 정보 저장',
  LIST_DELETION_REQUESTS: '삭제 요청 조회',
  PROCESS_DELETION_REQUEST: '계정 삭제 처리',
  RESOLVE_MAIL_CHECK: '삭제 메일 확인',
  LIST_MEMBERS: '회원 목록 조회',
  SEARCH_MEMBERS: '회원 검색',
  GET_MEMBER: '회원 상세 조회',
  LIST_MANAGERS: '관리자 목록 조회',
  CHANGE_ADMIN_ROLE: '관리자 권한 변경',
  LIST_ROLE_EVENTS: '변경 이력 조회',
  LIST_ACCESS_LOGS: '접속기록 조회',
}

/** 색과 글자로 같이 구분. 숫자는 HTTP 상태 코드 */
export function resultOf(status: number | null): { text: string; className: string } {
  if (status === null) return { text: '결과 모름', className: 'admin-badge--warn' }
  if (status < 400) return { text: `성공 ${status}`, className: 'admin-badge--done' }
  return { text: `${status < 500 ? '거절' : '오류'} ${status}`, className: 'admin-badge--warn' }
}

export interface AccessLogForm {
  userId: string
  from: string
  to: string
}

export const EMPTY_LOG_FORM: AccessLogForm = { userId: '', from: '', to: '' }

export function toLogQuery(
  form: AccessLogForm,
): { query: AccessLogQuery } | { problem: string; field: 'userId' | 'date' } {
  const query: AccessLogQuery = {}
  const text = form.userId.trim()
  if (text) {
    const id = Number(text)
    if (!/^\d+$/.test(text) || !Number.isSafeInteger(id) || id < 1)
      return { problem: '회원 번호는 숫자로 써 주세요.', field: 'userId' }
    query.user_id = id
  }
  if (form.from && form.to && form.from > form.to)
    return { problem: '시작 날짜가 끝 날짜보다 늦어요.', field: 'date' }
  if (form.from) query.date_from = form.from
  if (form.to) query.date_to = form.to
  return { query }
}
