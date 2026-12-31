import { beforeEach, describe, expect, it, vi } from 'vitest'
import { setAccessToken } from '../../api/client'
import { MealApiError } from '../../api/meals'
import { mealsApi } from '../../api/mealsApi'
import { afterUpload, eatenAtToSend, isUploadMissing, uploadMeals, uploadNotice, type UploadResult } from './uploadMeals'

vi.mock('../../api/mealsApi', () => ({ mealsApi: { uploadMeal: vi.fn() } }))

const upload = vi.mocked(mealsApi.uploadMeal)
const photo = (name: string) => new File(['x'], name, { type: 'image/jpeg' })
const files = [photo('1.jpg'), photo('2.jpg'), photo('3.jpg')]
const options = { target: null, shouldStop: () => false, onProgress: () => undefined, now: () => new Date('2026-12-24T12:00:00+09:00') }
const saved = (id: number) => ({ meal_id: id, task_id: `t${id}`, status: 'PENDING' as const })

beforeEach(() => {
  let id = 10
  upload.mockReset().mockImplementation(() => Promise.resolve(saved(++id)))
})

describe('uploadMeals', () => {
  it('앞 사진이 끝난 뒤에 다음 사진을 고른 순서대로 올림', async () => {
    let running = 0
    let id = 10
    upload.mockImplementation(async () => {
      running += 1
      expect(running).toBe(1)
      await Promise.resolve()
      running -= 1
      return saved(++id)
    })
    const progress: number[] = []
    const result = await uploadMeals(files, { ...options, onProgress: (n) => progress.push(n) })
    expect(result).toEqual({ total: 3, mealIds: [11, 12, 13], notStarted: 0, failures: [], stop: null })
    expect(upload.mock.calls.map(([file]) => file.name)).toEqual(['1.jpg', '2.jpg', '3.jpg'])
    expect(progress).toEqual([1, 2, 3])
  })

  it.each([413, 422, 429, 503])('%i로 한 장이 안 돼도 다음 사진을 올림', async (status) => {
    upload.mockResolvedValueOnce(saved(1)).mockRejectedValueOnce(new MealApiError(status, '안 돼요.'))
    const result = await uploadMeals(files, options)
    expect(result.mealIds).toEqual([1, 11])
    expect(result.failures).toEqual([{ photo: 2, status, message: '안 돼요.' }])
    expect(result.stop).toBeNull()
  })

  it('분석 등록만 실패하면(503 + meal_id) 기록이 있으므로 올린 것으로 셈', async () => {
    upload.mockRejectedValueOnce(new MealApiError(503, '작업을 시작하지 못했어요.', 7))
    const result = await uploadMeals(files, options)
    expect(result).toMatchObject({ mealIds: [7, 11, 12], notStarted: 1, failures: [] })
  })

  it.each([
    ['시간 초과나 네트워크 끊김', new Error('network')],
    ['500', new MealApiError(500, '오류')],
    ['504', new MealApiError(504, '오류')],
    ['409', new MealApiError(409, '상태가 바뀌었어요.')],
  ])('%s은 저장됐는지 몰라서 멈춤', async (_name, error) => {
    upload.mockResolvedValueOnce(saved(1)).mockRejectedValueOnce(error)
    const result = await uploadMeals(files, options)
    expect(result).toMatchObject({ mealIds: [1], failures: [], stop: { reason: 'UNSURE', photo: 2 } })
    expect(upload).toHaveBeenCalledTimes(2)
  })

  it.each([401, 404])('%i면 나머지도 안 되므로 멈춤', async (status) => {
    upload.mockRejectedValueOnce(new MealApiError(status, '안 돼요.'))
    const result = await uploadMeals(files, options)
    expect(result).toMatchObject({ mealIds: [], failures: [{ photo: 1, status }], stop: { reason: 'ERROR', photo: 1 } })
    expect(upload).toHaveBeenCalledTimes(1)
  })

  it('화면을 떠나면 올리던 사진까지만 올림', async () => {
    let left = false
    upload.mockImplementationOnce(async () => {
      left = true
      return saved(1)
    })
    const result = await uploadMeals(files, { ...options, shouldStop: () => left })
    expect(result).toMatchObject({ mealIds: [1], stop: { reason: 'LEFT', photo: 2 } })
    expect(upload).toHaveBeenCalledTimes(1)
  })

  it('올리는 사이 로그인이 바뀌면 남은 사진을 다른 계정에 올리지 않음', async () => {
    upload.mockImplementationOnce(async () => {
      setAccessToken(null)
      return saved(1)
    })
    const result = await uploadMeals(files, options)
    expect(result.stop).toEqual({ reason: 'LEFT', photo: 2 })
    expect(upload).toHaveBeenCalledTimes(1)
  })

  const eatenAts = async (target: Parameters<typeof uploadMeals>[1]['target'], times: string[]) => {
    const clock = times.map((time) => new Date(time))
    await uploadMeals(files.slice(0, times.length - 1), { ...options, target, now: () => clock.shift()! })
    return upload.mock.calls.map(([, eatenAt]) => eatenAt)
  }

  it('올리는 사이 끼니나 날짜가 넘어가도 시작할 때의 끼니로 보냄', async () => {
    // 첫 시각은 시작할 때, 나머지는 사진마다
    expect(await eatenAts(null, ['2026-12-24T10:57:30+09:00', '2026-12-24T10:57:30+09:00', '2026-12-24T11:00:05+09:00'])).toEqual([
      undefined,
      '2026-12-24T08:00:00+09:00',
    ])
  })

  it('곧 끼니나 날짜가 넘어가면 첫 사진도 대표 시각으로 보냄 (서버는 사진을 다 받은 시각으로 저장해서)', async () => {
    expect(await eatenAts(null, ['2026-12-24T10:59:50+09:00', '2026-12-24T10:59:50+09:00'])).toEqual(['2026-12-24T08:00:00+09:00'])
    upload.mockClear()
    expect(await eatenAts(null, ['2026-12-24T23:59:50+09:00', '2026-12-24T23:59:50+09:00', '2026-12-25T00:00:05+09:00'])).toEqual([
      '2026-12-24T18:30:00+09:00',
      '2026-12-24T18:30:00+09:00',
    ])
  })

  it('한 장이 토큰 갱신과 재전송까지 거쳐도(최대 70초) 시작한 끼니로 저장되게 여유를 둠', async () => {
    expect(await eatenAts(null, ['2026-12-24T10:58:50+09:00', '2026-12-24T10:58:50+09:00'])).toEqual(['2026-12-24T08:00:00+09:00'])
  })

  it('지난 끼니의 "+ 기록"으로 올리면 모두 그 끼니', async () => {
    const noon = '2026-12-24T12:00:00+09:00'
    expect(await eatenAts({ date: '2026-12-24', slot: '아침' }, [noon, noon, noon])).toEqual(['2026-12-24T08:00:00+09:00', '2026-12-24T08:00:00+09:00'])
  })
})

describe('uploadNotice', () => {
  const ok: UploadResult = { total: 3, mealIds: [1, 2, 3], notStarted: 0, failures: [], stop: null }

  it('모두 올렸으면 안내 없음', () => {
    expect(uploadNotice(ok)).toBeNull()
  })

  it('몇 번째 사진을 왜 못 올렸는지. 같은 이유는 한 번만', () => {
    const failures = [1, 3].map((n) => ({ photo: n, status: 422, message: '너무 어두워요.' }))
    expect(uploadNotice({ ...ok, mealIds: [2], failures })).toBe('사진 3장 중 1, 3번째를 올리지 못했어요. 너무 어두워요.')
  })

  it('이유가 다르면 이유마다 몇 번째 사진인지 알림', () => {
    const failures = [
      { photo: 1, status: 503, message: '지금은 사진이 많아요.' },
      { photo: 2, status: 422, message: '너무 어두워요.' },
      { photo: 3, status: 503, message: '지금은 사진이 많아요.' },
    ]
    expect(uploadNotice({ ...ok, mealIds: [], failures })).toBe(
      '사진 3장 중 1, 3번째를 올리지 못했어요. 지금은 사진이 많아요. 2번째를 올리지 못했어요. 너무 어두워요.',
    )
  })

  it('저장됐는지 모르면 다시 올리라고 하지 않고 목록을 보게 함', () => {
    expect(uploadNotice({ ...ok, mealIds: [1], stop: { reason: 'UNSURE', photo: 2 } })).toBe(
      '2번째 사진이 올라갔는지 확인하지 못했어요. 잠시 뒤 목록을 확인해 주세요. 남은 1장은 올리지 않았어요.',
    )
    expect(uploadNotice({ ...ok, mealIds: [1, 2], stop: { reason: 'UNSURE', photo: 3 } })).toBe(
      '3번째 사진이 올라갔는지 확인하지 못했어요. 잠시 뒤 목록을 확인해 주세요.',
    )
  })

  it('앞에서 실패한 사진이 있고 뒤에서 멈췄으면 둘 다 알림', () => {
    const failures = [{ photo: 1, status: 422, message: '너무 어두워요.' }]
    expect(uploadNotice({ ...ok, mealIds: [], failures, stop: { reason: 'UNSURE', photo: 2 } })).toBe(
      '사진 3장 중 1번째를 올리지 못했어요. 너무 어두워요. 2번째 사진이 올라갔는지 확인하지 못했어요. 잠시 뒤 목록을 확인해 주세요. 남은 1장은 올리지 않았어요.',
    )
  })

  it('오류로 멈췄으면 남은 사진도 못 올린 것으로 셈', () => {
    const failures = [{ photo: 2, status: 401, message: '로그인이 필요해요.' }]
    expect(uploadNotice({ ...ok, mealIds: [1], failures, stop: { reason: 'ERROR', photo: 2 } })).toBe(
      '사진 3장 중 2, 3번째를 올리지 못했어요. 로그인이 필요해요.',
    )
  })

  it('오류로 멈췄으면 남은 사진은 멈춘 이유와 묶음', () => {
    const failures = [
      { photo: 1, status: 422, message: '너무 어두워요.' },
      { photo: 2, status: 401, message: '로그인이 필요해요.' },
    ]
    expect(uploadNotice({ ...ok, total: 4, mealIds: [], failures, stop: { reason: 'ERROR', photo: 2 } })).toBe(
      '사진 4장 중 1번째를 올리지 못했어요. 너무 어두워요. 2, 3, 4번째를 올리지 못했어요. 로그인이 필요해요.',
    )
  })

  it('올렸지만 분석을 시작하지 못한 사진도 알림', () => {
    expect(uploadNotice({ ...ok, notStarted: 1 })).toBe('1장은 올렸지만 분석을 시작하지 못했어요. 다시 분석하거나 직접 골라 주세요.')
  })
})

describe('afterUpload', () => {
  const ok: UploadResult = { total: 3, mealIds: [11, 12, 13], notStarted: 0, failures: [], stop: null }
  const failure = { photo: 2, status: 422, message: '너무 어두워요.' }

  it('다 올렸으면 첫 사진의 음식 고르기를 열고 차례를 넘김', () => {
    expect(afterUpload(ok)).toEqual({ openId: 11, state: { queue: [11, 12, 13], uploadNotice: null } })
  })

  it('일부만 올렸으면 기록이 생긴 사진으로 열고 안내도 넘김', () => {
    expect(afterUpload({ ...ok, mealIds: [11, 13], failures: [failure] })).toEqual({
      openId: 11,
      state: { queue: [11, 13], uploadNotice: '사진 3장 중 2번째를 올리지 못했어요. 너무 어두워요.' },
    })
  })

  it('하나도 못 올렸으면 목록에 머묾', () => {
    expect(afterUpload({ ...ok, total: 2, mealIds: [], failures: [{ ...failure, photo: 1 }, failure] })).toEqual({ openId: null })
  })

  it.each(['UNSURE', 'ERROR', 'LEFT'] as const)('중간에 멈췄으면(%s) 앞 사진이 올라갔어도 목록에 머묾', (reason) => {
    expect(afterUpload({ ...ok, mealIds: [11], stop: { reason, photo: 2 } })).toEqual({ openId: null })
  })
})

describe('isUploadMissing', () => {
  const missing = (mealIds: number[], photo: number, status = 404): UploadResult => ({
    total: 3,
    mealIds,
    notStarted: 0,
    failures: [{ photo, status, message: '아직 준비 중인 기능이에요.' }],
    stop: { reason: 'ERROR', photo },
  })

  it('한 장도 못 올리고 404면 준비 중', () => {
    expect(isUploadMissing(missing([], 1))).toBe(true)
    expect(isUploadMissing(missing([], 1, 401))).toBe(false)
  })

  it('앞 사진이 올라갔으면 준비 중으로 덮지 않음 (목록과 안내를 보여 줌)', () => {
    expect(isUploadMissing(missing([11], 2))).toBe(false)
  })
})

describe('eatenAtToSend (누른 끼니로 저장되게 보낼 먹은 시각, 한 장과 여러 장이 같이 씀)', () => {
  const at = (time: string) => new Date(`2026-12-16T${time}+09:00`)

  it('보내는 사이 끼니가 넘어갈 것 같으면 대표 시각을 보냄', () => {
    expect(eatenAtToSend('2026-12-16', '점심', at('15:59:00'))).toBe('2026-12-16T12:30:00+09:00')
    expect(eatenAtToSend('2026-12-16', '아침', at('10:58:00'))).toBe('2026-12-16T08:00:00+09:00')
    expect(eatenAtToSend('2026-12-16', '저녁', at('23:59:00'))).toBe('2026-12-16T18:30:00+09:00') // 날짜가 넘어감
  })

  it('여유가 있으면 안 보냄 (서버가 지금으로 저장)', () => {
    expect(eatenAtToSend('2026-12-16', '점심', at('15:57:59'))).toBeUndefined()
    expect(eatenAtToSend('2026-12-16', '점심', at('11:00:00'))).toBeUndefined()
  })
})
