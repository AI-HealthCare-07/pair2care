import { describe, expect, it } from 'vitest'
import { nextInQueuePath, queueFromState, removeFromQueue, replaceInQueue, saveLabel } from './mealQueue'

describe('queueFromState', () => {
  const state = { day: '2026-12-24', queue: [11, 12, 13] }

  it('지금 식단의 순서와 다음 식단을 알려 줌', () => {
    expect(queueFromState(state, 11)).toEqual({ mealIds: [11, 12, 13], position: 1, nextId: 12 })
    expect(queueFromState(state, 12)).toEqual({ mealIds: [11, 12, 13], position: 2, nextId: 13 })
  })

  it('마지막이면 다음 식단이 없음', () => {
    expect(queueFromState(state, 13)).toEqual({ mealIds: [11, 12, 13], position: 3, nextId: null })
  })

  it('한 장만 남았으면 차례 없이 지금처럼', () => {
    expect(queueFromState({ queue: [11] }, 11)).toBeNull()
  })

  it('지금 식단이 차례에 없으면 차례 없이', () => {
    expect(queueFromState(state, 99)).toBeNull()
  })

  it.each([
    ['주소로 바로 들어옴', null],
    ['목록에서 들어옴', { day: '2026-12-24' }],
    ['배열이 아님', { queue: '11,12' }],
    ['번호가 아닌 값', { queue: [11, '12'] }],
    ['없는 번호', { queue: [11, 0] }],
    ['정수가 아님', { queue: [11, 12.5] }],
    ['같은 번호가 두 번', { queue: [11, 12, 11] }],
  ])('모양이 다르면 차례 없이: %s', (_name, broken) => {
    expect(queueFromState(broken, 11)).toBeNull()
  })
})

describe('차례 고치기', () => {
  it('사진을 바꾸면 새 기록이 같은 순서에 들어감', () => {
    const queue = replaceInQueue([11, 12, 13], 12, 20)
    expect(queue).toEqual([11, 20, 13])
    expect(queueFromState({ queue }, 20)).toMatchObject({ position: 2, nextId: 13 })
  })

  it('지우면 차례에서 빠지고 다음 사진이 그 순서가 됨', () => {
    const queue = removeFromQueue([11, 12, 13], 12)
    expect(queue).toEqual([11, 13])
    expect(queueFromState({ queue }, 13)).toMatchObject({ position: 2, nextId: null })
  })

  it('받은 배열은 바꾸지 않음 (화면 기록에 남은 state라서)', () => {
    const queue = [11, 12]
    replaceInQueue(queue, 11, 20)
    removeFromQueue(queue, 11)
    expect(queue).toEqual([11, 12])
  })
})

describe('차례로 고르기', () => {
  const at = (mealId: number) => queueFromState({ queue: [11, 12] }, mealId)!

  it('저장 버튼이 다음에 무엇이 나오는지 알려 줌. 차례가 없으면 지금 문구', () => {
    expect(saveLabel(at(11))).toBe('저장하고 다음 사진')
    expect(saveLabel(at(12))).toBe('저장하고 마치기')
    expect(saveLabel(null)).toBe('영양 분석 보기')
  })

  it('다음 사진의 음식 고르기로, 마지막이면 식단 목록으로', () => {
    expect(nextInQueuePath(at(11), '/records/meals')).toBe('/records/meals/12')
    expect(nextInQueuePath(at(12), '/records/meals?date=2026-12-23')).toBe('/records/meals?date=2026-12-23')
  })
})
