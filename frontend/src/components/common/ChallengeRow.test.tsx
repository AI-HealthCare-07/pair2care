import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import ChallengeRow from './ChallengeRow'

const row = (who?: string) =>
  renderToStaticMarkup(createElement(ChallengeRow, { title: '점심 후 10분 걷기', who, onToggle: () => {} }))

describe('ChallengeRow', () => {
  it('체크 버튼 이름에 누구와 하는지도 들어감 (제목이 같은 챌린지 구별, #694 CodeRabbit)', () => {
    expect(row('민수님과 둘이')).toContain('aria-label="점심 후 10분 걷기 체크, 민수님과 둘이"')
  })

  it('나만 하는 챌린지는 제목만', () => {
    expect(row()).toContain('aria-label="점심 후 10분 걷기 체크"')
  })
})
