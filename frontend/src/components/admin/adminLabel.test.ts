import { describe, expect, it } from 'vitest'
import type { AdminMealItem } from '../../api/admin'
import type { Food } from '../../api/meals'
import { labelBody, nameProblem, percent, quickNames } from './adminLabel'

const food = (id: number, model_label: string) => ({ id, model_label, name: `${model_label}_식약처` }) as Food
const FOODS = [food(5, '김밥'), food(14, '육개장')]

describe('labelBody', () => {
  it('18종 이름과 같으면 food_id를 붙이고 앞뒤 공백을 뺌', () => {
    expect(labelBody('  김밥 ', FOODS)).toEqual({ name: '김밥', food_id: 5 })
  })

  it('18종에 없는 음식은 이름만 보냄', () => {
    expect(labelBody('쫀득이', FOODS)).toEqual({ name: '쫀득이', food_id: null })
  })
})

describe('nameProblem', () => {
  it('비었거나 50자를 넘으면 막음', () => {
    expect(nameProblem('   ')).toBe('정답 음식 이름을 써 주세요.')
    expect(nameProblem('가'.repeat(51))).toBe('이름은 50자까지 쓸 수 있어요.')
    expect(nameProblem('가'.repeat(50))).toBeNull()
  })
})

describe('quickNames', () => {
  it('사용자 선택을 앞에 두고 후보와 겹치면 한 번만', () => {
    const item = {
      candidates: [
        { food_id: 12, name: '비빔밥', score: 0.5 },
        { food_id: 5, name: '김밥', score: 0.3 },
      ],
      chosen_food: { id: 5, name: '김밥' },
    } as AdminMealItem
    expect(quickNames(item)).toEqual(['김밥', '비빔밥'])
  })
})

describe('percent', () => {
  it('반올림한 퍼센트', () => {
    expect(percent(0.414)).toBe('41%')
  })
})
