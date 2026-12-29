import { beforeEach, describe, expect, it, vi } from 'vitest'
import { MAX_CHECKS, READ_FAILED, READ_LATE, REASON_TEXT, readCheckupPhoto } from './checkupOcr'
import { apiFetch } from './client'
import { waitForTask } from './events'

vi.mock('./client', async (importOriginal) => ({ ...(await importOriginal<typeof import('./client')>()), apiFetch: vi.fn() }))
vi.mock('./events', () => ({ waitForTask: vi.fn() }))

const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
const result = (status: 'PENDING' | 'COMPLETED' | 'FAILED', values: object | null = null, reason: string | null = null) =>
  json(200, { task_id: 't1', status, values, needs_check: ['hba1c'], found_count: values ? 2 : 0, reason })
const photo = new File(['x'], 'sheet.jpg', { type: 'image/jpeg' })

describe('readCheckupPhoto (4-6-1, 4-6-2)', () => {
  beforeEach(() => {
    vi.mocked(apiFetch).mockReset()
    vi.mocked(waitForTask).mockReset().mockResolvedValue(undefined)
  })

  it('사진을 multipart로 올리고, SSE를 기다렸다가 같은 작업 ID로 읽은 값을 받음', async () => {
    vi.mocked(apiFetch)
      .mockResolvedValueOnce(json(202, { task_id: 't1', status: 'PENDING' }))
      .mockResolvedValueOnce(result('PENDING'))
      .mockResolvedValueOnce(result('COMPLETED', { systolic_bp: 134, hba1c: 5.8 }))
    expect(await readCheckupPhoto(photo)).toEqual({
      kind: 'done',
      values: { systolic_bp: 134, hba1c: 5.8 },
      needsCheck: ['hba1c'],
      foundCount: 2,
    })
    const [path, options] = vi.mocked(apiFetch).mock.calls[0]
    expect(path).toBe('/checkup-records/ocr')
    expect(options?.body).toBeInstanceOf(FormData)
    expect(vi.mocked(apiFetch).mock.calls[2][0]).toBe('/checkup-records/ocr/t1')
    expect(vi.mocked(waitForTask).mock.calls[0][0]({ task_id: 't1', task_type: 'CHECKUP_OCR', target_id: 0, status: 'COMPLETED' })).toBe(true)
  })

  it('FAILED, 404(10분 지남), 1분 넘게 PENDING은 실패 문장', async () => {
    vi.mocked(apiFetch).mockResolvedValueOnce(json(202, { task_id: 't1' })).mockResolvedValueOnce(result('FAILED'))
    expect(await readCheckupPhoto(photo)).toEqual({ kind: 'failed', message: READ_FAILED })

    vi.mocked(apiFetch)
      .mockResolvedValueOnce(json(202, { task_id: 't1' }))
      .mockResolvedValueOnce(json(404, { detail: '결과를 찾을 수 없어요. 사진을 다시 올려 주세요.' }))
    expect(await readCheckupPhoto(photo)).toEqual({ kind: 'failed', message: '결과를 찾을 수 없어요. 사진을 다시 올려 주세요.' })

    vi.mocked(apiFetch).mockReset().mockResolvedValueOnce(json(202, { task_id: 't1' })).mockImplementation(async () => result('PENDING'))
    expect(await readCheckupPhoto(photo)).toEqual({ kind: 'failed', message: READ_LATE })
    expect(apiFetch).toHaveBeenCalledTimes(1 + MAX_CHECKS)
  })

  it('잠긴 PDF는 비밀번호를 묻게 알리고, 비밀번호는 같은 요청에 실어 보냄', async () => {
    const pdf = new File(['%PDF-'], 'r.pdf', { type: 'application/pdf' })
    vi.mocked(apiFetch).mockResolvedValueOnce(json(202, { task_id: 't1' })).mockResolvedValueOnce(result('COMPLETED', {}, 'PDF_LOCKED'))
    expect(await readCheckupPhoto(pdf)).toEqual({ kind: 'locked', isWrong: false })
    expect((vi.mocked(apiFetch).mock.calls[0][1]?.body as FormData).has('pdf_password')).toBe(false)

    vi.mocked(apiFetch).mockReset().mockResolvedValueOnce(json(202, { task_id: 't1' })).mockResolvedValueOnce(result('COMPLETED', {}, 'PDF_WRONG_PASSWORD'))
    expect(await readCheckupPhoto(pdf, undefined, '1234')).toEqual({ kind: 'locked', isWrong: true })
    expect((vi.mocked(apiFetch).mock.calls[0][1]?.body as FormData).get('pdf_password')).toBe('1234')
  })

  it.each(['PDF_UNREADABLE'])('%s PDF는 캡처해서 올리라는 문장', async (reason) => {
    vi.mocked(apiFetch)
      .mockResolvedValueOnce(json(202, { task_id: 't1' }))
      .mockResolvedValueOnce(result('COMPLETED', {}, reason))
    expect(await readCheckupPhoto(new File(['%PDF-'], 'r.pdf', { type: 'application/pdf' }))).toEqual({
      kind: 'failed',
      message: REASON_TEXT[reason],
    })
  })

  it('하루 10번 초과(429)는 서버 문구로 던짐', async () => {
    vi.mocked(apiFetch).mockResolvedValueOnce(json(429, { detail: '오늘 결과지 인식은 10번까지 할 수 있어요. 직접 입력해 주세요.', code: 'CHECKUP_OCR_DAILY_LIMIT' }))
    await expect(readCheckupPhoto(photo)).rejects.toMatchObject({ status: 429, code: 'CHECKUP_OCR_DAILY_LIMIT' })
  })
})
