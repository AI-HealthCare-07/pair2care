import { renderToStaticMarkup } from 'react-dom/server'
import { expect, it } from 'vitest'
import MealDayNav from './MealDayNav'

const render = (day: string, disabled = false) =>
  renderToStaticMarkup(<MealDayNav id="day" day={day} today="2026-12-23" disabled={disabled} onChange={() => undefined} onToday={() => undefined} />)
const button = (html: string, label: string) => html.match(new RegExp(`<button[^>]*aria-label="${label}"[^>]*>`))?.[0]

it('오늘이면 다음 날은 막히고 "오늘 보기"는 없음', () => {
  const html = render('2026-12-23')
  expect(html).toContain('12월 23일 (수)')
  expect(button(html, '이전 날')).not.toContain('disabled')
  expect(button(html, '다음 날')).toContain('disabled')
  expect(html).not.toContain('오늘 보기')
})

it('지난날이면 앞뒤로 옮길 수 있고 "오늘 보기"가 나옴', () => {
  const html = render('2026-12-22')
  expect(html).toContain('12월 22일 (화)')
  expect(button(html, '다음 날')).not.toContain('disabled')
  expect(html).toContain('오늘 보기')
})

it('사진을 올리는 중에는 날짜를 못 옮김 (실패 안내를 놓치지 않게)', () => {
  expect(render('2026-12-22', true).match(/disabled=""/g)).toHaveLength(3)
})
