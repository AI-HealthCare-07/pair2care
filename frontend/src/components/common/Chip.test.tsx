import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import Chip from './Chip'

describe('Chip', () => {
  it('action 칩은 켜짐 상태가 없어 토글로 읽히지 않음 (#448 현지 리뷰)', () => {
    const html = renderToStaticMarkup(createElement(Chip, { mode: 'action' }, '물어보기'))
    expect(html).not.toContain('aria-pressed')
    expect(html).not.toContain('role=')
  })

  it('기본 칩은 그대로 aria-pressed', () => {
    expect(renderToStaticMarkup(createElement(Chip, { selected: true }, '필터'))).toContain('aria-pressed="true"')
  })
})
