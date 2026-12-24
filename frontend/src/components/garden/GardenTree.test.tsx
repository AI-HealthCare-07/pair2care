import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { expect, it } from 'vitest'
import GardenTree from './GardenTree'

it('토닥이는 물을 주는 동안에만 보임', () => {
  const tree = { stage: 1, scene: null }
  expect(renderToStaticMarkup(createElement(GardenTree, { ...tree, watering: true }))).toContain('todak-water.webp')
  expect(renderToStaticMarkup(createElement(GardenTree, tree))).not.toContain('todak')
})
