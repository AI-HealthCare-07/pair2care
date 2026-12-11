// frontend/src/api/recommendations.test.ts
// 11-2 저장본 없음 : 서버가 200 null을 주면 null (12/10부터 404 대신), 바뀌기 전 서버의 404도 null

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { setAccessToken } from './client'
import { getDailyRecommendation } from './recommendations'

beforeEach(() => setAccessToken('t')) // 로그인한 뒤 (토큰이 비면 갱신부터 감)
afterEach(() => {
  vi.unstubAllGlobals()
  setAccessToken(null)
})

describe('getDailyRecommendation', () => {
  it('200 null이면 null (오늘 저장본 없음)', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('null', { status: 200 })))
    expect(await getDailyRecommendation()).toBeNull()
  })

  it('바뀌기 전 서버의 404도 null', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('{"detail":"저장된 오늘의 추천이 없어요."}', { status: 404 })))
    expect(await getDailyRecommendation()).toBeNull()
  })
})
