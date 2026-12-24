// frontend/src/components/meal/mealQueue.ts
// 여러 장을 올린 뒤 음식 고르기(S-22)를 차례로 잇는 정보. 화면을 옮길 때 state의 queue에 식단 번호 목록만 넘김
//  - 지금 순서는 주소의 식단 번호로 찾음 → 새로고침해도 남고, 순서를 따로 적어 두다 어긋날 일이 없음

export interface MealQueue {
  mealIds: number[]
  /** 지금 식단이 몇 번째인지 (1부터) */
  position: number
  /** 다음 식단. 마지막이면 null */
  nextId: number | null
}

const isMealId = (value: unknown): value is number => Number.isInteger(value) && (value as number) > 0

/** 화면 state에서 차례를 읽음. 없거나, 모양이 다르거나, 한 장뿐이면 null (한 장 올린 것과 같은 화면) */
export function queueFromState(state: unknown, mealId: number): MealQueue | null {
  const mealIds = (state as { queue?: unknown } | null)?.queue
  if (!Array.isArray(mealIds) || !mealIds.every(isMealId)) return null
  if (mealIds.length < 2 || new Set(mealIds).size !== mealIds.length) return null
  const index = mealIds.indexOf(mealId)
  if (index === -1) return null
  return { mealIds, position: index + 1, nextId: mealIds[index + 1] ?? null }
}

/** 사진을 바꿔 식단 번호가 달라졌을 때. 순서는 그대로 */
export function replaceInQueue(mealIds: number[], oldId: number, newId: number): number[] {
  return mealIds.map((id) => (id === oldId ? newId : id))
}

/** 기록을 지웠을 때 */
export function removeFromQueue(mealIds: number[], mealId: number): number[] {
  return mealIds.filter((id) => id !== mealId)
}

/** 음식 고르기의 저장 버튼 문구. 차례가 없으면 저장한 뒤 영양 결과(S-23)로 감 */
export function saveLabel(queue: MealQueue | null): string {
  if (!queue) return '영양 분석 보기'
  return queue.nextId === null ? '저장하고 마치기' : '저장하고 다음 사진'
}

/** 저장하거나 건너뛴 뒤 갈 곳: 다음 사진의 음식 고르기, 마지막이면 식단 목록 */
export function nextInQueuePath(queue: MealQueue, listPath: string): string {
  return queue.nextId === null ? listPath : `/records/meals/${queue.nextId}`
}
