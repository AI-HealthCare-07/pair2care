// frontend/src/components/meal/mealExtras.ts
// 같이 먹은 밥과 반찬 (S-22 고르기, S-23과 목록 표시). 각각 1인분으로 끼니 영양값에 더함 (api.md 10-5)

import type { ExtraFood, Food } from '../../api/meals'

// foods에 밥, 반찬 구분이 없어 이름으로 찾음 (12/24 팀 결정). 이 순서로 보여 줌
const RICE_NAMES = ['쌀밥', '잡곡밥']
const SIDE_NAMES = ['배추김치', '깍두기', '콩나물무침', '시금치나물', '달걀프라이']

export interface ExtraOption {
  id: number
  name: string
}

export interface ExtraOptions {
  rice: ExtraOption[]
  sides: ExtraOption[]
}

/** 음식 목록(10-8)에서 고를 수 있는 밥과 반찬. 하나도 없으면 null */
export function extraOptions(foods: Food[]): ExtraOptions | null {
  const find = (names: string[]) =>
    names.flatMap((name) => foods.filter((food) => food.name === name).slice(0, 1).map(({ id }) => ({ id, name })))
  const options = { rice: find(RICE_NAMES), sides: find(SIDE_NAMES) }
  return options.rice.length + options.sides.length > 0 ? options : null
}

const isRice = (id: number, options: ExtraOptions) => options.rice.some((rice) => rice.id === id)

/** 누르면 켜고 끔. 밥은 하나만이라 다른 밥을 누르면 바뀜 */
export function toggleExtra(ids: number[], id: number, options: ExtraOptions): number[] {
  if (ids.includes(id)) return ids.filter((other) => other !== id)
  return [...(isRice(id, options) ? ids.filter((other) => !isRice(other, options)) : ids), id]
}

/** 고른 음식이 이미 밥인지 (비빔밥, 김밥, 볶음밥 등) → 밥을 또 더하지 않음 */
export function isRiceDish(label: string): boolean {
  return label.endsWith('밥')
}

/** 저장할 때 보낼 extra_food_ids. 버튼을 못 보여 줬으면 undefined (보내지 않아 저장된 값을 그대로 둠) */
export function extraIdsToSave(
  ids: number[],
  label: string,
  options: ExtraOptions | null,
  saved: ExtraFood[] = [],
): number[] | undefined {
  if (!options) {
    // 저장된 밥이 비빔밥 같은 음식에 또 더해지는 것만 막음
    const kept = saved.filter((extra) => !RICE_NAMES.includes(extra.name))
    return isRiceDish(label) && kept.length < saved.length ? kept.map((extra) => extra.food_id) : undefined
  }
  const order = [...options.rice, ...options.sides].map((option) => option.id)
  const sorted = [...ids].sort((a, b) => order.indexOf(a) - order.indexOf(b)) // 화면에 "쌀밥, 배추김치"로 나오게
  return isRiceDish(label) ? sorted.filter((id) => !isRice(id, options)) : sorted
}

/** '쌀밥, 배추김치'. 없거나 이 값이 없던 서버 응답이면 null */
export function extraFoodNames(extras: ExtraFood[] | undefined): string | null {
  return extras?.length ? extras.map((extra) => extra.name).join(', ') : null
}
