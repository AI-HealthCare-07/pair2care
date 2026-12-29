import { describe, expect, it } from 'vitest'
import type { AdminMealItem } from '../../api/admin'
import { labelBody, nameProblem, noAnswerText, percent, quickNames } from './adminLabel'

describe('labelBody', () => {
  it('앞뒤 공백만 빼고 이름만 보냄 (분류 음식은 서버가 정함)', () => {
    expect(labelBody('  김밥 ')).toEqual({ name: '김밥' })
  })
})

describe('noAnswerText', () => {
  it('거른 사진과 답을 못 낸 사진을 나눠서 말함', () => {
    expect(noAnswerText({ is_food_suspect: true })).toBe('음식이 아닌 것 같다고 봄')
    expect(noAnswerText({ is_food_suspect: false })).toBe('모델 답 없음')
  })
})

describe('nameProblem', () => {
  it('비었거나 50자를 넘으면 막음', () => {
    expect(nameProblem('   ')).toBe('정답 음식 이름을 써 주세요.')
    expect(nameProblem('가'.repeat(51))).toBe('이름은 50자까지 쓸 수 있어요.')
    expect(nameProblem('가'.repeat(50))).toBeNull()
  })

  it('/ 가 들어가면 막음 (14-4 주소)', () => {
    expect(nameProblem('김밥/라면')).toBe('이름에 / 는 쓸 수 없어요.')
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
