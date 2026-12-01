// frontend/src/api/client.test.ts
// apiFetch 시간 제한: 서버가 멈추면 ApiError(0, TIMEOUT), 화면이 취소한 건 그대로 AbortError

import { afterEach, describe, expect, it, vi } from 'vitest'
import { anySignal, ApiError, apiFetch, onSessionExpired, TIMEOUT_DETAIL } from './client'

// 응답 없이 멈춘 서버: signal이 끊길 때만 reject
function hangingFetch(_url: string, init: RequestInit): Promise<Response> {
  return new Promise((_resolve, reject) => {
    init.signal?.addEventListener('abort', () => reject(init.signal?.reason))
  })
}

// 시간 제한을 손으로 끊을 수 있게 AbortSignal.timeout을 바꿔 끼움
function controllableTimeout() {
  const controller = new AbortController()
  const spy = vi.spyOn(AbortSignal, 'timeout').mockReturnValue(controller.signal)
  return { fire: () => controller.abort(new DOMException('timed out', 'TimeoutError')), spy }
}

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('apiFetch 시간 제한', () => {
  it('시간이 지나면 ApiError(0, TIMEOUT)', async () => {
    vi.stubGlobal('fetch', vi.fn(hangingFetch))
    const timeout = controllableTimeout()
    const pending = apiFetch('/users/me')
    timeout.fire()
    const error = await pending.catch((problem: unknown) => problem)
    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({ status: 0, code: 'TIMEOUT', message: TIMEOUT_DETAIL })
    expect(timeout.spy).toHaveBeenCalledWith(10_000)
  })

  it('화면이 취소한 요청은 AbortError 그대로 (시간 초과 아님)', async () => {
    vi.stubGlobal('fetch', vi.fn(hangingFetch))
    controllableTimeout()
    const controller = new AbortController()
    const pending = apiFetch('/users/me', { signal: controller.signal })
    controller.abort()
    await expect(pending).rejects.toMatchObject({ name: 'AbortError' })
  })

  it('사진 업로드는 30초', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('{}', { status: 201 })))
    const timeout = controllableTimeout()
    await apiFetch('/meals', { method: 'POST', body: new FormData() })
    expect(timeout.spy).toHaveBeenCalledWith(30_000)
  })
})

describe('세션 만료 알림', () => {
  afterEach(() => onSessionExpired(null))

  it('401 뒤 refresh도 실패하면 알림 한 번', async () => {
    const listener = vi.fn()
    onSessionExpired(listener)
    vi.stubGlobal('fetch', vi.fn(async () => new Response('{}', { status: 401 })))
    const res = await apiFetch('/users/me')
    expect(res.status).toBe(401)
    expect(listener).toHaveBeenCalledTimes(1)
  })

  it('키 교체로 access·refresh 서명이 둘 다 틀리면(둘 다 401) 갱신 한 번 시도 뒤 로그인 화면 알림', async () => {
    const listener = vi.fn()
    onSessionExpired(listener)
    const relogin = () => new Response(JSON.stringify({ detail: '다시 로그인해 주세요.' }), { status: 401 })
    const fetchMock = vi.fn().mockResolvedValueOnce(relogin()).mockResolvedValueOnce(relogin()) // 3-1 저장, refresh
    vi.stubGlobal('fetch', fetchMock)
    const res = await apiFetch('/health-profiles', { method: 'POST', body: '{}' })
    expect(res.status).toBe(401)
    expect(fetchMock).toHaveBeenCalledTimes(2) // 원래 요청 + refresh 한 번 (재시도 안 함)
    expect(listener).toHaveBeenCalledTimes(1)
  })

  it('refresh가 성공하면 알림 없음', async () => {
    const listener = vi.fn()
    onSessionExpired(listener)
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response('{}', { status: 401 })) // /users/me
      .mockResolvedValueOnce(new Response(JSON.stringify({ access_token: 't' }), { status: 200 })) // refresh
      .mockResolvedValueOnce(new Response('{}', { status: 200 })) // 다시 /users/me
    vi.stubGlobal('fetch', fetchMock)
    expect((await apiFetch('/users/me')).status).toBe(200)
    expect(listener).not.toHaveBeenCalled()
  })
})

describe('anySignal (AbortSignal.any 없는 브라우저)', () => {
  function withoutAny(run: () => void) {
    const original = AbortSignal.any
    Object.defineProperty(AbortSignal, 'any', { value: undefined, configurable: true })
    try {
      run()
    } finally {
      Object.defineProperty(AbortSignal, 'any', { value: original, configurable: true })
    }
  }

  it('둘 중 먼저 끊긴 쪽의 이유로 끊김', () => {
    withoutAny(() => {
      const a = new AbortController()
      const b = new AbortController()
      const merged = anySignal([a.signal, b.signal])
      expect(merged.aborted).toBe(false)
      b.abort('timeout')
      expect(merged.aborted).toBe(true)
      expect(merged.reason).toBe('timeout')
    })
  })

  it('이미 끊긴 신호가 있으면 바로 끊김', () => {
    withoutAny(() => {
      const a = new AbortController()
      a.abort('gone')
      expect(anySignal([a.signal, new AbortController().signal]).reason).toBe('gone')
    })
  })
})
