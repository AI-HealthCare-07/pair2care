import { renderToStaticMarkup } from 'react-dom/server'
import { expect, it } from 'vitest'
import GlucoseAlertCard from './GlucoseAlertCard'

it('혈당이 낮을 때 삼킬 수 있는 사람에게만 주스를 권함 (#683)', () => {
  expect(renderToStaticMarkup(<GlucoseAlertCard level="low" />)).toContain('삼킬 수 있으면 주스를 반 컵 정도 마시고')
  expect(renderToStaticMarkup(<GlucoseAlertCard level="high" />)).not.toContain('주스')
})

it('혈당이 낮을 때만 삼키기 어려우면 119에 연락하라는 말과 전화 버튼을 보여 줌 (#704)', () => {
  const low = renderToStaticMarkup(<GlucoseAlertCard level="low" />)
  expect(low).toContain('삼키기 어려우면 음식이나 음료를 주지 말고 바로 119에 연락하세요.')
  expect(low).toContain('href="tel:119"')
  expect(renderToStaticMarkup(<GlucoseAlertCard level="high" />)).not.toContain('119')
})
