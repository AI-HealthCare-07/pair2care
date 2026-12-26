// 기록 고치기, 지우기 (api.md 6-3) : 주소와 보내는 값, 이미 지운 기록 처리
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { apiFetch } from './client'
import { deleteHealthLog, updateHealthLog } from './healthLogs'

vi.mock('./client', async (importOriginal) => ({ ...(await importOriginal<typeof import('./client')>()), apiFetch: vi.fn() }))

const answer = (status: number, body: unknown = null) => vi.mocked(apiFetch).mockResolvedValue(new Response(status === 204 ? null : JSON.stringify(body), { status }))

describe('기록 고치기와 지우기 (6-3)', () => {
  beforeEach(() => vi.mocked(apiFetch).mockReset())

  it('바뀐 값만 PATCH로 보내고, 메모 안내가 있으면 돌려줌', async () => {
    const notice = { title: '혹시 마음이 힘드신가요?', message: '109에 전화해 보세요.', phone: '109' }
    answer(200, { id: 9, crisis_notice: notice })
    expect(await updateHealthLog(9, { memo: null })).toEqual(notice)
    expect(apiFetch).toHaveBeenCalledWith('/health-logs/9', { method: 'PATCH', body: '{"memo":null}' })
  })
  it('고치지 못하면 서버 문구를 그대로 던짐', async () => {
    answer(409, { detail: '그 날짜에는 이미 기록이 있어요. 그 기록을 고쳐 주세요.' })
    await expect(updateHealthLog(9, { measured_at: '2026-12-25T21:10' })).rejects.toThrow('그 날짜에는 이미 기록이 있어요.')
  })
  it('지우기는 204와 404(이미 지움)를 성공으로, 나머지는 오류로', async () => {
    answer(204)
    await deleteHealthLog(9)
    expect(apiFetch).toHaveBeenCalledWith('/health-logs/9', { method: 'DELETE' })
    answer(404, { detail: '기록을 찾을 수 없어요.' })
    await expect(deleteHealthLog(9)).resolves.toBeUndefined()
    answer(500, { detail: '오류' })
    await expect(deleteHealthLog(9)).rejects.toThrow()
  })
})
