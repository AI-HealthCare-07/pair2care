// frontend/src/api/crisisNotice.ts
// 자유 입력에 위기 표현이 있을 때 서버가 응답에 붙이는 109 안내 (REQ-NFR-015, api.md 6-1, 8-7)
// 화면은 문구를 만들지 않고 서버가 준 그대로 보여 줌. 없으면 null

export interface CrisisNotice {
  title: string
  message: string
  phone: string
}

/** 응답 본문에서 crisis_notice만 안전하게 꺼냄 (모양이 다르면 null) */
export function readCrisisNotice(body: unknown): CrisisNotice | null {
  if (!body || typeof body !== 'object') return null
  const notice = (body as { crisis_notice?: unknown }).crisis_notice
  if (!notice || typeof notice !== 'object') return null
  const { title, message, phone } = notice as Record<string, unknown>
  if (typeof title !== 'string' || typeof message !== 'string' || typeof phone !== 'string') return null
  return { title, message, phone }
}
