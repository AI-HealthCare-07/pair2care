// frontend/src/components/admin/adminLabel.ts
// 백오피스 정답 라벨 입력 규칙 (api.md 14-2). 이름만 보내고 18종 음식은 서버가 이름으로 정함.
import type { AdminMealItem } from '../../api/admin'
import type { MealLabelBody } from '../../api/admin'

export const NAME_MAX = 50

/** 입력한 이름 → 보낼 본문 (앞뒤 공백만 뺌) */
export function labelBody(name: string): MealLabelBody {
  return { name: name.trim() }
}

/** 저장 버튼을 막을 이유 (없으면 null) */
export function nameProblem(name: string): string | null {
  const trimmed = name.trim()
  if (!trimmed) return '정답 음식 이름을 써 주세요.'
  if (trimmed.length > NAME_MAX) return `이름은 ${NAME_MAX}자까지 쓸 수 있어요.`
  if (trimmed.includes('/')) return '이름에 / 는 쓸 수 없어요.' // 14-4 주소에 이름이 들어감
  return null
}

/** 빠르게 고를 이름: 모델 후보와 사용자 선택 (중복 없이, 후보 순서) */
export function quickNames(item: AdminMealItem): string[] {
  const names = item.candidates.map((c) => c.name)
  if (item.chosen_food) names.unshift(item.chosen_food.name)
  return [...new Set(names)]
}

/** 후보가 없는 사진의 "모델 추측" 글. 음식이 아닌 것 같다고 거른 것과 분석 실패를 나눔 (api.md 14-1) */
export function noAnswerText(item: Pick<AdminMealItem, 'is_food_suspect'>): string {
  return item.is_food_suspect ? '음식이 아닌 것 같다고 봄' : '모델 답 없음'
}

/** 점수 → "41%" */
export const percent = (score: number) => `${Math.round(score * 100)}%`
