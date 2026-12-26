// frontend/src/api/client.test.ts
// apiFetch 시간 제한: 서버가 멈추면 ApiError(0, TIMEOUT), 화면이 취소한 건 그대로 AbortError

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  anySignal,
  ApiError,
  apiFetch,
  DEFAULT_ERROR_DETAIL,
  handleOtherTabAuth,
  hasServerDetail,
  onSessionExpired,
  setAccessToken,
  accountOf,
  TIMEOUT_DETAIL,
} from './client'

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
  beforeEach(() => setAccessToken('t')) // 로그인한 뒤 : 갱신 먼저가 끼지 않게
  afterEach(() => setAccessToken(null))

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
  beforeEach(() => setAccessToken('t')) // 쓰다가 토큰이 만료된 경우
  afterEach(() => {
    onSessionExpired(null)
    setAccessToken(null)
  })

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

describe('새로고침 뒤 토큰이 비었을 때 갱신 먼저 (콘솔 401, 4주차 멘토링 8번)', () => {
  afterEach(() => {
    onSessionExpired(null)
    setAccessToken(null)
  })

  it('갱신이 되면 토큰 없는 요청을 안 보냄 (401 없음)', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify({ access_token: 'new' }), { status: 200 })) // refresh
      .mockResolvedValueOnce(new Response('{}', { status: 200 })) // /users/me
    vi.stubGlobal('fetch', fetchMock)
    expect((await apiFetch('/users/me')).status).toBe(200)
    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(String(fetchMock.mock.calls[0][0])).toContain('/auth/token/refresh')
    expect(new Headers(fetchMock.mock.calls[1][1].headers).get('Authorization')).toBe('Bearer new')
  })

  it('로그인 안 했으면 갱신 401 하나로 끝내고 원래 요청은 안 보냄', async () => {
    const listener = vi.fn()
    onSessionExpired(listener)
    const fetchMock = vi.fn(async () => new Response('{}', { status: 401 }))
    vi.stubGlobal('fetch', fetchMock)
    expect((await apiFetch('/users/me')).status).toBe(401)
    expect(fetchMock).toHaveBeenCalledTimes(1) // refresh만
    expect(listener).toHaveBeenCalledTimes(1)
  })

  it.each([502, 503, 429])('갱신이 %i이면 로그인 화면으로 보내지 않고 던짐 (배포 중, 요청 제한)', async (status) => {
    const listener = vi.fn()
    onSessionExpired(listener)
    vi.stubGlobal('fetch', vi.fn(async () => new Response('<html>', { status })))
    await expect(apiFetch('/users/me')).rejects.toMatchObject({ status })
    expect(listener).not.toHaveBeenCalled()
  })

  it('갱신이 네트워크 오류면 그대로 던짐 (오프라인이면 로그인 화면이 아니라 오류 화면)', async () => {
    const listener = vi.fn()
    onSessionExpired(listener)
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('Failed to fetch') }))
    await expect(apiFetch('/users/me')).rejects.toThrow('Failed to fetch')
    expect(listener).not.toHaveBeenCalled()
  })

  it('갱신이 도는 사이 로그인했으면 옛 갱신이 실패해도 새 토큰으로 계속 감', async () => {
    const listener = vi.fn()
    onSessionExpired(listener)
    const fetchMock = vi
      .fn()
      .mockImplementationOnce(async () => {
        setAccessToken('login') // 갱신 응답이 늦는 동안 로그인 완료
        return new Response('{}', { status: 401 })
      })
      .mockResolvedValueOnce(new Response('{}', { status: 200 })) // /users/me
    vi.stubGlobal('fetch', fetchMock)
    expect((await apiFetch('/users/me')).status).toBe(200)
    expect(new Headers(fetchMock.mock.calls[1][1].headers).get('Authorization')).toBe('Bearer login')
    expect(listener).not.toHaveBeenCalled()
  })

  it('로그인, 가입처럼 isRetry로 부르면 갱신 먼저 안 함', async () => {
    const fetchMock = vi.fn<(url: string) => Promise<Response>>(async () => new Response('{}', { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)
    await apiFetch('/auth/login', { method: 'POST', body: '{}' }, true)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(String(fetchMock.mock.calls[0][0])).toContain('/auth/login')
  })
})

/** user_id만 든 가짜 JWT (서버 tokens.py for_user와 같은 키, 서명은 안 봄) */
const jwt = (userId: number) => `h.${btoa(JSON.stringify({ user_id: userId })).replace(/=+$/, '')}.s`
const ok = (body: object) => new Response(JSON.stringify(body), { status: 200 })
const authOf = (fetchMock: ReturnType<typeof vi.fn>, call: number) => new Headers(fetchMock.mock.calls[call][1].headers).get('Authorization')

describe('토큰 갱신과 로그인, 로그아웃이 겹칠 때 (#345 세대 번호)', () => {
  beforeEach(() => setAccessToken(jwt(1))) // 1번 회원으로 쓰다가
  afterEach(() => {
    onSessionExpired(null)
    setAccessToken(null)
  })

  it('갱신을 기다리는 사이 다시 로그인하면 옛 갱신 성공이 새 토큰을 덮어쓰지 않음', async () => {
    const listener = vi.fn()
    onSessionExpired(listener)
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response('{}', { status: 401 })) // /users/me 만료
      .mockImplementationOnce(async () => {
        setAccessToken(jwt(2)) // 갱신 응답이 늦는 동안 로그아웃하고 2번으로 로그인
        return ok({ access_token: jwt(1) }) // 옛 세션(1번) 갱신 결과
      })
      .mockResolvedValue(ok({}))
    vi.stubGlobal('fetch', fetchMock)
    expect((await apiFetch('/users/me')).status).toBe(401) // 옛 요청은 그대로 끝남 (2번 토큰으로 다시 보내지 않음)
    await apiFetch('/users/me')
    expect(authOf(fetchMock, 2)).toBe(`Bearer ${jwt(2)}`) // 새 세션 토큰 유지
    expect(listener).not.toHaveBeenCalled()
  })

  it('옛 갱신 실패가 새 세션을 지우거나 만료 처리하지 않음', async () => {
    const listener = vi.fn()
    onSessionExpired(listener)
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response('{}', { status: 401 }))
      .mockImplementationOnce(async () => {
        setAccessToken(jwt(2))
        return new Response('{}', { status: 401 }) // 옛 갱신 실패
      })
      .mockResolvedValue(ok({}))
    vi.stubGlobal('fetch', fetchMock)
    await apiFetch('/users/me')
    await apiFetch('/users/me')
    expect(authOf(fetchMock, 2)).toBe(`Bearer ${jwt(2)}`)
    expect(listener).not.toHaveBeenCalled()
  })

  it('세션 변경이 없으면 동시 401은 갱신 한 번을 같이 기다리고 새 토큰으로 다시 보냄', async () => {
    const fetchMock = vi.fn<(url: string, init: RequestInit) => Promise<Response>>(async (url) =>
      String(url).includes('/auth/token/refresh') ? ok({ access_token: jwt(1) + 'x' }) : new Response('{}', { status: 401 }),
    )
    vi.stubGlobal('fetch', fetchMock)
    await Promise.all([apiFetch('/a'), apiFetch('/b')])
    expect(fetchMock.mock.calls.filter(([url]) => String(url).includes('/auth/token/refresh'))).toHaveLength(1)
    const retried = fetchMock.mock.calls.filter(([url, init]) => !String(url).includes('refresh') && new Headers(init.headers).get('Authorization') === `Bearer ${jwt(1)}x`)
    expect(retried).toHaveLength(2)
  })

  it('다른 탭에서 다른 계정으로 바뀌면 토큰을 버리고 로그인 화면, 같은 계정이면 그대로', async () => {
    const listener = vi.fn()
    onSessionExpired(listener)
    handleOtherTabAuth('1') // 다른 탭에서 같은 1번으로 다시 로그인
    expect(listener).not.toHaveBeenCalled()
    handleOtherTabAuth('2') // 다른 탭에서 2번으로 로그인
    expect(listener).toHaveBeenCalledTimes(1)
    const fetchMock = vi.fn<(url: string) => Promise<Response>>(async () => new Response("{}", { status: 401 })) // 토큰이 비어서 갱신부터 감
    vi.stubGlobal('fetch', fetchMock)
    await apiFetch('/users/me')
    expect(String(fetchMock.mock.calls[0][0])).toContain('/auth/token/refresh') // 1번 토큰으로 보내지 않음
  })

  it('accountOf : JWT user_id, 형식이 아니면 null', () => {
    expect(accountOf(jwt(7))).toBe('7')
    expect(accountOf('t')).toBeNull()
    expect(accountOf(null)).toBeNull()
  })

  it('보낸 뒤 401 전에 다른 계정으로 로그인하면 갱신도 재전송도 안 함 (현지 #365)', async () => {
    const listener = vi.fn()
    onSessionExpired(listener)
    const fetchMock = vi.fn().mockImplementationOnce(async () => {
      setAccessToken(jwt(2)) // 1번으로 보낸 POST가 도는 사이 2번 로그인
      return new Response('{}', { status: 401 })
    })
    vi.stubGlobal('fetch', fetchMock)
    expect((await apiFetch('/health-logs', { method: 'POST', body: '{}' })).status).toBe(401)
    expect(fetchMock).toHaveBeenCalledTimes(1) // 갱신, 2번 토큰 재전송 없음
    expect(listener).not.toHaveBeenCalled()
  })

  it('다른 탭에서 로그아웃하면 이 탭도 로그인 화면', () => {
    const listener = vi.fn()
    onSessionExpired(listener)
    handleOtherTabAuth(null)
    expect(listener).toHaveBeenCalledTimes(1)
  })
})

describe('토큰 없는 탭의 첫 갱신 중 다른 탭 알림 (CodeRabbit #365)', () => {
  afterEach(() => {
    onSessionExpired(null)
    setAccessToken(null)
  })

  // 첫 갱신 응답이 늦는 동안 다른 탭 알림이 오고, 갱신은 1번 토큰을 받음 → 그다음 요청의 Authorization
  async function firstRefreshWith(otherAccount: string | null) {
    setAccessToken(null)
    const fetchMock = vi
      .fn()
      .mockImplementationOnce(async () => {
        handleOtherTabAuth(otherAccount)
        return ok({ access_token: jwt(1) })
      })
      .mockResolvedValue(ok({}))
    vi.stubGlobal('fetch', fetchMock)
    await apiFetch('/users/me')
    return fetchMock.mock.calls.length > 1 ? authOf(fetchMock, 1) : null
  }

  it('다른 탭이 다른 계정으로 로그인했으면 옛 쿠키로 받은 1번 토큰은 버림', async () => {
    expect(await firstRefreshWith('2')).toBeNull() // 1번 토큰으로 /users/me를 안 보냄
  })
  it('다른 탭이 로그아웃했으면 버림', async () => {
    expect(await firstRefreshWith(null)).toBeNull()
  })
  it('다른 탭이 같은 계정으로 로그인했으면 그대로 씀', async () => {
    expect(await firstRefreshWith('1')).toBe(`Bearer ${jwt(1)}`)
  })
})

describe('다른 탭 로그인 알림보다 이 탭의 401이 먼저 올 때 (CodeRabbit #628)', () => {
  afterEach(() => {
    onSessionExpired(null)
    setAccessToken(null)
  })

  // before 토큰으로 쓰다가 저장 요청이 401을 받고, 공유 쿠키로 갱신하니 received 토큰이 옴
  async function saveWithRefresh(before: string | null, received: string) {
    setAccessToken(before)
    const listener = vi.fn()
    onSessionExpired(listener)
    const fetchMock = vi.fn<(url: string, init: RequestInit) => Promise<Response>>(async (url, init) => {
      if (url.includes('/auth/token/refresh')) return ok({ access_token: received })
      return new Headers(init.headers).get('Authorization') === `Bearer ${received}` ? ok({}) : new Response('{}', { status: 401 })
    })
    vi.stubGlobal('fetch', fetchMock)
    const res = await apiFetch('/health-logs', { method: 'POST', body: '{}' })
    const saves = fetchMock.mock.calls
      .filter(([url]) => url.includes('/health-logs'))
      .map(([, init]) => new Headers(init.headers).get('Authorization'))
    return { status: res.status, saves, listener }
  }

  it('갱신으로 다른 계정 토큰을 받으면 다시 보내지 않고 세션을 끝냄', async () => {
    const { status, saves, listener } = await saveWithRefresh(jwt(1), jwt(2))
    expect(saves).toEqual([`Bearer ${jwt(1)}`]) // 1번 화면의 기록이 2번 토큰으로 나가지 않음
    expect(status).toBe(401)
    expect(listener).toHaveBeenCalledTimes(1)
  })

  it('같은 계정 토큰이면 전처럼 새 토큰으로 다시 보냄', async () => {
    const { status, saves, listener } = await saveWithRefresh(jwt(1), `${jwt(1)}x`)
    expect(saves).toEqual([`Bearer ${jwt(1)}`, `Bearer ${jwt(1)}x`])
    expect(status).toBe(200)
    expect(listener).not.toHaveBeenCalled()
  })

  it('토큰이 없던 첫 갱신은 비교할 계정이 없어 받은 토큰을 그대로 씀', async () => {
    const { status, saves, listener } = await saveWithRefresh(null, jwt(2))
    expect(saves).toEqual([`Bearer ${jwt(2)}`])
    expect(status).toBe(200)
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

describe('hasServerDetail (400 대신 422, api.md 1장)', () => {
  it.each([
    [new ApiError(422, '체중은 25~300 사이로 입력해 주세요.'), true], // 규칙 위반 422 문구는 그대로 보여 줌
    [new ApiError(409, '그 날짜에는 이미 기록이 있어요.'), true],
    [new ApiError(400, '검진 수치를 하나 이상 입력해 주세요.'), true], // 서버를 바꾸기 전 400도 같이 받음
    [new ApiError(422, DEFAULT_ERROR_DETAIL), false], // FastAPI 형식 검사(detail 배열)는 화면 문구로
    [new ApiError(500, '서버 오류'), false],
    [new Error('연결 끊김'), false],
  ])('%#: %s → %s', (err, expected) => {
    expect(hasServerDetail(err)).toBe(expected)
  })
})
