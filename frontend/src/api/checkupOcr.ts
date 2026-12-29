// frontend/src/api/checkupOcr.ts
// 4-6 결과지 사진이나 PDF로 검진 칸 채우기 (REQ-PROF-003). 건강in 등에서 받은 PDF도 됨. 올리면 202 → 워커가 읽음 → SSE task 이벤트(CHECKUP_OCR) → 4-6-2로 읽은 값
//  - 읽은 값은 저장되지 않음. 화면이 칸을 채우고 사용자가 원본과 비교해 고친 뒤 4-1로 저장 (source: OCR)
import { apiFetch, toApiError } from './client'
import { waitForTask } from './events'
import type { CheckupKey } from '../checkup/checkupFields'

const useMock = import.meta.env.VITE_USE_MOCK === 'true'
const RECHECK_MS = 3000 // SSE 알림을 놓쳐도 이만큼마다 4-6-2를 다시 봄
export const MAX_CHECKS = 20 // 3초 x 20 = 1분. 보통 4초 안팎 (CLOVA + LLM 한 번)
export const MAX_WAIT_MS = 60_000 // 조회가 느려도 1분을 넘기지 않게 경과 시간으로도 끊음 (#381 chat.ts와 같게, #382 현지 리뷰)

export type OcrKey = 'checked_on' | CheckupKey
export type OcrValues = Partial<Record<OcrKey, string | number | null>>

export type OcrRead =
  | { kind: 'done'; values: OcrValues; needsCheck: OcrKey[]; foundCount: number }
  | { kind: 'failed'; message: string }
  | { kind: 'locked'; isWrong: boolean } // 비밀번호가 걸린 PDF. isWrong이면 넣은 비밀번호로 안 열림

export const READ_FAILED = '사진을 읽지 못했어요. 다시 올리거나 직접 입력해 주세요.'
export const READ_LATE = '사진을 읽는 데 오래 걸리고 있어요. 잠시 뒤 다시 올리거나 직접 입력해 주세요.'
// 4-6-2 reason별 문장 (비밀번호 걸린 PDF는 문장 대신 비밀번호 칸을 보여 줌, kind locked)
export const REASON_TEXT: Record<string, string> = {
  PDF_UNREADABLE: '이 PDF는 글자를 꺼낼 수 없게 만들어져 있어요. 수치 표가 있는 쪽을 캡처해서 한 장씩 올려 주세요.',
}

interface OcrBody {
  status: 'PENDING' | 'COMPLETED' | 'FAILED'
  values: OcrValues | null
  needs_check: OcrKey[]
  found_count: number
  reason: string | null
}

/** 4-6-1 올리기 → 같은 작업 ID로 4-6-2 결과를 기다림. 413, 422, 429, 503은 ApiError(서버 문구) */
export async function readCheckupPhoto(image: File, signal?: AbortSignal, pdfPassword?: string): Promise<OcrRead> {
  if (useMock) return mockRead(image, pdfPassword)
  const form = new FormData()
  form.append('image', image)
  if (pdfPassword) form.append('pdf_password', pdfPassword)
  const res = await apiFetch('/checkup-records/ocr', { method: 'POST', body: form, signal })
  if (!res.ok) throw await toApiError(res)
  const { task_id: taskId } = (await res.json()) as { task_id: string }
  const stop = signal ?? new AbortController().signal
  const started = Date.now()
  for (let check = 0; check < MAX_CHECKS && Date.now() - started < MAX_WAIT_MS; check++) {
    if (check > 0) await waitForTask((event) => event.task_id === taskId, RECHECK_MS, stop)
    const next = await apiFetch('/checkup-records/ocr/' + encodeURIComponent(taskId), { signal })
    if (next.status === 404) return { kind: 'failed', message: (await toApiError(next)).message }
    if (!next.ok) throw await toApiError(next)
    const body = (await next.json()) as OcrBody
    if (body.status === 'FAILED' || (body.status === 'COMPLETED' && !body.values)) return { kind: 'failed', message: READ_FAILED }
    if (body.reason === 'PDF_LOCKED' || body.reason === 'PDF_WRONG_PASSWORD') return { kind: 'locked', isWrong: body.reason === 'PDF_WRONG_PASSWORD' }
    if (body.status === 'COMPLETED' && body.reason) return { kind: 'failed', message: REASON_TEXT[body.reason] ?? READ_FAILED }
    if (body.status === 'COMPLETED' && body.values) {
      return { kind: 'done', values: body.values, needsCheck: body.needs_check, foundCount: body.found_count }
    }
  }
  return { kind: 'failed', message: READ_LATE }
}

// 가짜 모드 : 이름에 locked가 있는 파일은 잠긴 PDF, 비밀번호는 1234
function mockRead(image: File, pdfPassword?: string): OcrRead {
  if (!image.name.includes('locked') || pdfPassword === '1234') return MOCK_READ
  return { kind: 'locked', isWrong: pdfPassword !== undefined }
}

// 가짜 모드 : api.md 4-6-2 예시 (당화혈색소는 확인 필요)
const MOCK_READ: OcrRead = {
  kind: 'done',
  values: {
    checked_on: '2026-11-20',
    systolic_bp: 134,
    diastolic_bp: 86,
    fasting_glucose: 108,
    waist_cm: 91,
    triglyceride: 162,
    hdl_cholesterol: 44,
    hba1c: 5.8,
  },
  needsCheck: ['hba1c'],
  foundCount: 8,
}
