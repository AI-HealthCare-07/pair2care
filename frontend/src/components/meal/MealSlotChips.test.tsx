// frontend/src/components/meal/MealSlotChips.test.tsx
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import MealSlotChips from './MealSlotChips'
import type { Slot } from './mealSlots'

const render = (value: Slot, now: string, disabled = false) =>
  renderToStaticMarkup(
    <MealSlotChips value={value} eatenAt="2026-12-16T08:00:00+09:00" now={new Date(now)} disabled={disabled} onChange={() => {}} />,
  )
/** 끼니마다 버튼의 상태 */
const chips = (html: string) =>
  [...html.matchAll(/<button([^>]*)>(.*?)<\/button>/g)].map(([, attrs, label]) => ({
    label: label.replace(/<[^>]+>/g, ''),
    checked: attrs.includes('aria-checked="true"'),
    disabled: /\sdisabled/.test(attrs),
  }))

describe('MealSlotChips (음식 고르기의 끼니 고르기)', () => {
  it('지금 끼니가 선택된 채 세 끼를 보여 줌', () => {
    const html = render('점심', '2026-12-16T19:00:00+09:00')
    expect(chips(html)).toEqual([
      { label: '아침', checked: false, disabled: false },
      { label: '점심', checked: true, disabled: false },
      { label: '저녁', checked: false, disabled: false },
    ])
    expect(html).not.toContain('아직')
  })

  it('오늘 아직 안 온 끼니는 못 누르고 이유를 알려 줌', () => {
    const html = render('아침', '2026-12-16T12:00:00+09:00')
    expect(chips(html).map((chip) => chip.disabled)).toEqual([false, false, true])
    expect(html).toContain('아직 안 된 끼니는 고를 수 없어요')
  })

  it('지난날 기록은 이른 시간에도 어느 끼니로든 바꿀 수 있음', () => {
    expect(chips(render('아침', '2026-12-17T07:00:00+09:00')).some((chip) => chip.disabled)).toBe(false)
  })

  it('저장하는 중이면 모두 못 누름', () => {
    expect(chips(render('아침', '2026-12-16T19:00:00+09:00', true)).every((chip) => chip.disabled)).toBe(true)
  })
})
