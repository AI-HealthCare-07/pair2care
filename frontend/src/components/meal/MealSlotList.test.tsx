// frontend/src/components/meal/MealSlotList.test.tsx
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import type { MealListItem } from '../../api/meals'
import MealSlotList, { type SlotNotice } from './MealSlotList'

const meal = (id: number, hhmm: string, name: string | null, kcal: number | null = null): MealListItem =>
  ({
    id,
    image_url: '',
    eaten_at: `2026-11-30T${hhmm}:00+09:00`,
    status: 'COMPLETED',
    food: name && { id, name, model_label: name },
    portion: 1,
    nutrients: name && { kcal },
  }) as MealListItem

const render = (items: MealListItem[], canAdd = true, notice: SlotNotice | null = null) =>
  renderToStaticMarkup(<MealSlotList items={items} canAdd={canAdd} disabled={false} notice={notice} onOpen={() => {}} onAdd={() => {}} />)
/** 태그를 빼고 글자만 */
const text = (html: string) => html.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim()

describe('MealSlotList (식단 탭의 끼니 칸)', () => {
  it('오늘은 기록이 없어도 세 끼가 모두 보이고 칸마다 "+ 기록"', () => {
    const html = render([])
    expect(text(html)).toBe('아침 + 기록 아직 기록하지 않았어요 점심 + 기록 아직 기록하지 않았어요 저녁 + 기록 아직 기록하지 않았어요')
    for (const slot of ['아침', '점심', '저녁']) expect(html).toContain(`aria-label="${slot} + 기록"`)
  })

  it('같은 끼니는 이름 하나 아래로 묶이고 열량을 더함', () => {
    const html = render([meal(1, '12:00', '비빔밥', 590.4), meal(2, '13:00', '떡볶이', 140.3)])
    expect(html.match(/<h3/g)).toHaveLength(3)
    expect(text(html)).toContain('점심 731 kcal + 기록 비빔밥 1인분 590 kcal › 떡볶이 1인분 140 kcal ›')
  })

  it('열량 정보가 없으면 끼니에도 "정보 없음", 음식을 안 골랐으면 끼니 열량을 안 보임', () => {
    expect(text(render([meal(1, '08:00', '닭개장', null)]))).toContain('아침 정보 없음 + 기록 닭개장 1인분 정보 없음')
    expect(text(render([meal(1, '08:00', null)]))).toContain('아침 + 기록 음식을 골라 주세요 ›')
  })

  it('지난날은 기록이 있는 끼니만 보이고 "+ 기록"이 없음', () => {
    const html = render([meal(1, '19:00', '비빔밥', 590)], false)
    expect(text(html)).toBe('저녁 590 kcal 비빔밥 1인분 590 kcal ›')
  })

  it('기록할 수 없다는 안내는 누른 끼니 칸 안에만 보임 (#707 elin-115 님)', () => {
    const html = render([meal(1, '12:00', '비빔밥', 590)], true, { slot: '점심', text: '점심은 오전 11시부터 기록할 수 있어요.' })
    expect(text(html)).toContain('점심 590 kcal + 기록 점심은 오전 11시부터 기록할 수 있어요. 비빔밥 1인분')
    expect(html.match(/role="alert"/g)).toHaveLength(1)
  })
})
