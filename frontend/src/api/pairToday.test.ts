import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { setAccessToken } from './client'
import { sendCheer } from './pairToday'

const answer = (status: number, body: unknown) => vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(body), { status })))
beforeEach(() => setAccessToken('t'))
afterEach(() => {
  vi.unstubAllGlobals()
  setAccessToken(null)
})

it('보낸 말은 서버가 저장한 글로 돌려줌 (공백을 정리해서 저장함)', async () => {
  answer(201, { sent_cheer: '꾸준함이 멋져요' })
  expect(await sendCheer(30, ' 꾸준함이  멋져요 ')).toEqual({ kind: 'sent', message: '꾸준함이 멋져요' })
  expect(fetch).toHaveBeenCalledWith(expect.stringContaining('/challenges/30/cheers'), expect.objectContaining({ method: 'POST', body: JSON.stringify({ message: ' 꾸준함이  멋져요 ' }) }))
})

it('위기 표현이면 보내지 않았다는 문구와 상담 안내를 같이 돌려줌', async () => {
  const notice = { title: '혹시 마음이 힘드신가요?', message: '109에 전화해 보세요.', phone: '109' }
  answer(422, { detail: '이 글은 짝꿍에게 보내지 않았어요.', code: 'CRISIS_CHEER', crisis_notice: notice })
  expect(await sendCheer(30, '글')).toEqual({ kind: 'crisis', message: '이 글은 짝꿍에게 보내지 않았어요.', notice })
})

it('다시 눌러도 같은 거절(404, 409, 429)은 closed, 잠깐 실패는 아님', async () => {
  answer(429, { detail: '오늘은 이미 응원을 보냈어요.' })
  expect(await sendCheer(30, '글')).toEqual({ kind: 'failed', message: '오늘은 이미 응원을 보냈어요.', closed: true })
  answer(500, {})
  expect(await sendCheer(30, '글')).toMatchObject({ kind: 'failed', closed: false })
  vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('offline') }))
  expect(await sendCheer(30, '글')).toMatchObject({ kind: 'failed', closed: false })
})
