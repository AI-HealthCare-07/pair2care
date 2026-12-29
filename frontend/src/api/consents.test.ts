import { afterEach, beforeEach, expect, it, vi } from 'vitest'

// 재동의 저장 순서 (api.md 2-6). 서버는 하나씩만 받고, 필수 3종이 끝나면 다시 묻지 않음
const sent: { agreement: string; is_agreed: boolean; version: string }[] = []
let failAt: string | null = null

beforeEach(() => {
  sent.length = 0
  failAt = null
  vi.stubGlobal('fetch', async (url: string, init?: RequestInit) => {
    if (url.endsWith('/auth/token/refresh')) return Response.json({ access_token: 'a.b.c' })
    if (init?.method !== 'POST') return Response.json({ items: [], needs_reconsent: true })
    const body = JSON.parse(String(init.body))
    if (body.agreement === failAt) return Response.json({ detail: '서버 오류' }, { status: 500 })
    sent.push(body)
    return Response.json(body, { status: 201 })
  })
})
afterEach(() => vi.unstubAllGlobals())

const agreed = { TERMS: true, PRIVACY: true, SENSITIVE_HEALTH: true, MODEL_IMPROVEMENT: false, USAGE_ANALYTICS: false }

it('서버가 준 needs_reconsent를 그대로 봄', async () => {
  const { readNeedsReconsent } = await import('./consents')
  expect(await readNeedsReconsent()).toBe(true)
})

it('선택 동의를 먼저, 안 고른 것도 꺼짐으로 보냄 (전에 켠 동의가 남지 않게)', async () => {
  const { saveReconsent } = await import('./consents')
  await saveReconsent(agreed)
  expect(sent.map((item) => [item.agreement, item.is_agreed])).toEqual([
    ['MODEL_IMPROVEMENT', false],
    ['USAGE_ANALYTICS', false],
    ['TERMS', true],
    ['PRIVACY', true],
    ['SENSITIVE_HEALTH', true],
  ])
})

it('선택 동의 저장이 실패하면 필수 동의를 보내지 않음 (다시 물을 수 있게)', async () => {
  failAt = 'MODEL_IMPROVEMENT'
  const { saveReconsent } = await import('./consents')
  await expect(saveReconsent(agreed)).rejects.toThrow()
  expect(sent).toEqual([])
})
