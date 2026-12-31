// frontend/src/components/meal/replaceMeal.ts
// 식단 사진 바꾸기. 바꾸는 API가 없어서 새로 올리고(10-1) 앞 기록을 지움(10-7)

import { MealApiError } from '../../api/meals'
import { mealsApi } from '../../api/mealsApi'
import { slotChange, type Slot } from './mealSlots'

/**
 * 새 사진을 먼저 올림 → 올리기에 실패하면 앞 기록이 그대로 남음.
 * 먹은 시각은 앞 기록 것을 그대로 보내서 끼니와 날짜가 바뀌지 않음. 화면에서 끼니를 바꿨으면(slot) 그 끼니의 시각.
 * oldRemoved가 false면 앞 기록을 지우지 못해 둘 다 남은 것
 */
export async function replaceMeal(
  old: { id: number; eaten_at: string },
  file: File,
  slot: Slot | null = null,
  now = new Date(),
): Promise<{ mealId: number; oldRemoved: boolean }> {
  const eatenAt = (slot && slotChange(old.eaten_at, slot, now).eatenAt) ?? old.eaten_at
  const { meal_id } = await mealsApi.uploadMeal(file, eatenAt)
  try {
    await mealsApi.deleteMeal(old.id)
    return { mealId: meal_id, oldRemoved: true }
  } catch (err) {
    // 404는 다른 기기에서 이미 지운 것
    return { mealId: meal_id, oldRemoved: err instanceof MealApiError && err.status === 404 }
  }
}
