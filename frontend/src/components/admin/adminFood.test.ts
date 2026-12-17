import { describe, expect, it } from 'vitest'
import type { FoodCandidateItem } from '../../api/admin'
import { formFrom, toBody, type FoodForm } from './adminFood'

const empty: FoodCandidateItem = { name: '쫀득이', photo_count: 3, nutrition: null }

function filled(overrides: Partial<FoodForm> = {}): FoodForm {
  return {
    ...formFrom(empty),
    mfds_code: ' D000-01 ',
    serving_size: '30',
    nutrients: { kcal: '98.5', carbs_g: '22', sugar_g: '', sodium_mg: '35', protein_g: '0.8', fat_g: '' },
    ...overrides,
  }
}

describe('formFrom', () => {
  it('영양 정보가 없으면 빈 칸, 단위는 G', () => {
    const form = formFrom(empty)
    expect(form.mfds_code).toBe('')
    expect(form.serving_unit).toBe('G')
    expect(form.nutrients.kcal).toBe('')
  })

  it('있으면 값을 글자로, null은 빈 칸', () => {
    const form = formFrom({
      ...empty,
      nutrition: {
        mfds_code: 'D1', serving_size: 200, serving_unit: 'ML', kcal: 300, carbs_g: null, sugar_g: 1,
        sodium_mg: 2, protein_g: 3, fat_g: 4, updated_at: '2026-12-17T10:00:00+09:00',
      },
    })
    expect(form).toMatchObject({ mfds_code: 'D1', serving_size: '200', serving_unit: 'ML' })
    expect(form.nutrients).toMatchObject({ kcal: '300', carbs_g: '' })
  })
})

describe('toBody', () => {
  it('코드 앞뒤 공백을 빼고 숫자로, 빈 영양 칸은 null', () => {
    expect(toBody(filled())).toEqual({
      body: {
        mfds_code: 'D000-01', serving_size: 30, serving_unit: 'G',
        kcal: 98.5, carbs_g: 22, sugar_g: null, sodium_mg: 35, protein_g: 0.8, fat_g: null,
      },
    })
  })

  it('식약처 코드는 필수 (출처)', () => {
    expect(toBody(filled({ mfds_code: '  ' }))).toEqual({ problem: '식약처 식품코드를 써 주세요.' })
  })

  it('1인분 양은 0보다 커야 하고 영양값은 음수, 글자, 소수 셋째 자리를 막음', () => {
    expect(toBody(filled({ serving_size: '0' }))).toHaveProperty('problem')
    for (const bad of ['-1', 'abc', '1.234']) {
      expect(toBody(filled({ nutrients: { ...filled().nutrients, kcal: bad } }))).toEqual({
        problem: '열량 값은 0 이상 숫자로 써 주세요 (소수 둘째 자리까지).',
      })
    }
  })
})
