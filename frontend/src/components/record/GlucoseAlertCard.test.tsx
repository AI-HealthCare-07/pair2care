import { renderToStaticMarkup } from 'react-dom/server'
import { expect, it } from 'vitest'
import GlucoseAlertCard from './GlucoseAlertCard'

it('혈당이 낮을 때 삼킬 수 있는 사람에게만 주스를 권함 (#683)', () => {
  expect(renderToStaticMarkup(<GlucoseAlertCard level="low" />)).toContain('삼킬 수 있으면 주스를 반 컵 정도 마시고')
  expect(renderToStaticMarkup(<GlucoseAlertCard level="high" />)).not.toContain('주스')
})
