import { beforeEach, describe, expect, it, vi } from 'vitest'
import { MealApiError } from '../../api/meals'
import { mealsApi } from '../../api/mealsApi'
import { photoFileError } from './mealPhotoFile'
import { replaceMeal } from './replaceMeal'

vi.mock('../../api/mealsApi', () => ({ mealsApi: { uploadMeal: vi.fn(), deleteMeal: vi.fn() } }))

const upload = vi.mocked(mealsApi.uploadMeal)
const remove = vi.mocked(mealsApi.deleteMeal)
const old = { id: 7, eaten_at: '2026-12-23T08:00:00+09:00' }
const file = new File(['x'], 'a.jpg', { type: 'image/jpeg' })

describe('replaceMeal', () => {
  beforeEach(() => {
    upload.mockReset().mockResolvedValue({ meal_id: 8, task_id: 't', status: 'PENDING' })
    remove.mockReset().mockResolvedValue(undefined)
  })

  it('먹은 시각을 그대로 보내 새로 올린 다음 앞 기록을 지움', async () => {
    expect(await replaceMeal(old, file)).toEqual({ mealId: 8, oldRemoved: true })
    expect(upload).toHaveBeenCalledWith(file, old.eaten_at)
    expect(remove).toHaveBeenCalledWith(7)
    expect(upload.mock.invocationCallOrder[0]).toBeLessThan(remove.mock.invocationCallOrder[0])
  })

  it('끼니를 바꾼 뒤면 새 사진을 바꾼 끼니의 시각으로 올림', async () => {
    const now = new Date('2026-12-23T19:00:00+09:00')
    await replaceMeal(old, file, '점심', now)
    expect(upload).toHaveBeenLastCalledWith(file, '2026-12-23T12:30:00+09:00')
    await replaceMeal(old, file, '아침', now) // 같은 끼니를 눌렀으면 원래 시각
    expect(upload).toHaveBeenLastCalledWith(file, old.eaten_at)
  })

  it('올리기에 실패하면 앞 기록을 지우지 않음', async () => {
    upload.mockRejectedValue(new MealApiError(503, '잠시 후 다시 올려 주세요.'))
    await expect(replaceMeal(old, file)).rejects.toThrow('잠시 후 다시 올려 주세요.')
    expect(remove).not.toHaveBeenCalled()
  })

  it('앞 기록이 이미 없으면(404) 지운 것으로 보고, 다른 오류면 남았다고 알림', async () => {
    remove.mockRejectedValueOnce(new MealApiError(404, '없어요'))
    expect((await replaceMeal(old, file)).oldRemoved).toBe(true)
    remove.mockRejectedValueOnce(new Error('network'))
    expect(await replaceMeal(old, file)).toEqual({ mealId: 8, oldRemoved: false })
  })
})

describe('photoFileError', () => {
  it('형식과 10MB를 확인함', () => {
    expect(photoFileError({ type: 'image/webp', size: 10 * 1024 * 1024 })).toBeNull()
    expect(photoFileError({ type: 'image/gif', size: 1 })).toContain('jpg')
    expect(photoFileError({ type: 'image/png', size: 10 * 1024 * 1024 + 1 })).toContain('10MB')
  })
})
