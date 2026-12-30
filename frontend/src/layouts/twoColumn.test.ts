import { expect, it } from 'vitest'
import { MEALS_TAB, RECORD_TYPES } from '../records/recordTypes'
import { isTwoColumn } from './twoColumn'

it('탭 화면 다섯 개와 기록의 모든 항목은 두 줄 (blood-pressure처럼 줄표가 있어도)', () => {
  const records = [MEALS_TAB.path, ...RECORD_TYPES.map((type) => `/records/${type.kind}`)]
  for (const path of ['/home', '/challenges', '/pairs', '/records', '/my', ...records]) expect(isTwoColumn(path), path).toBe(true)
})

it('챌린지 상세와 지난 챌린지는 폰 폭 그대로', () => {
  expect(isTwoColumn('/challenges/3')).toBe(false)
  expect(isTwoColumn('/challenges/past')).toBe(false)
})
