// frontend/src/components/admin/adminLabel.ts
// 백오피스 정답 라벨 입력 규칙 (api.md 14-2). 이름은 글자로 받고, 18종 이름과 똑같으면 그 음식 id도 같이 보냄.
import type { AdminMealItem } from '../../api/admin'
import type { MealLabelBody } from '../../api/admin'
import type { Food } from '../../api/meals'

export const NAME_MAX = 50

/** 입력한 이름 → 보낼 본문. 앞뒤 공백을 빼고, 18종 이름(model_label)과 같으면 food_id를 붙임 */
export function labelBody(name: string, foods: Food[]): MealLabelBody {
  const trimmed = name.trim()
  const food = foods.find((f) => f.model_label === trimmed)
  return { name: trimmed, food_id: food ? food.id : null }
}

/** 저장 버튼을 막을 이유 (없으면 null) */
export function nameProblem(name: string): string | null {
  const trimmed = name.trim()
  if (!trimmed) return '정답 음식 이름을 써 주세요.'
  if (trimmed.length > NAME_MAX) return `이름은 ${NAME_MAX}자까지 쓸 수 있어요.`
  return null
}

/** 빠르게 고를 이름: 모델 후보와 사용자 선택 (중복 없이, 후보 순서) */
export function quickNames(item: AdminMealItem): string[] {
  const names = item.candidates.map((c) => c.name)
  if (item.chosen_food) names.unshift(item.chosen_food.name)
  return [...new Set(names)]
}

/** 점수 → "41%" */
export const percent = (score: number) => `${Math.round(score * 100)}%`
