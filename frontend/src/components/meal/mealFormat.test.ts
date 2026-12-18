import { describe, expect, it } from 'vitest'
import { foodName } from './mealFormat'

describe('foodName (화면에 보여 줄 음식 이름)', () => {
  it('사진 분류 음식은 식약처 이름 대신 분류 모델 이름', () => {
    expect(foodName({ name: '육개장_간편조리세트_닭개장', model_label: '닭개장' })).toBe('닭개장')
  })

  it('검색용 음식은 model_label이 없어서 name', () => {
    expect(foodName({ name: '콤비네이션피자', model_label: null })).toBe('콤비네이션피자')
  })
})
