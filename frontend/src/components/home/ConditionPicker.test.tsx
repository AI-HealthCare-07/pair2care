import { renderToStaticMarkup } from 'react-dom/server'
import { expect, it } from 'vitest'
import ConditionPicker from './ConditionPicker'

it('버튼마다 말랑이가 있고, 화면 낭독기는 글자만 읽음', () => {
  const html = renderToStaticMarkup(<ConditionPicker />)
  expect(html.match(/<svg[^>]*class="mallangi"[^>]*aria-hidden="true"/g)).toHaveLength(3)
  for (const label of ['좋음', '보통', '나쁨']) expect(html).toContain(`</svg>${label}`)
  expect(html).not.toContain('mallangi-pop')
})
