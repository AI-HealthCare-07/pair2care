// frontend/src/components/meal/mealSlots.test.ts
import { describe, expect, it } from 'vitest'
import type { MealListItem } from '../../api/meals'
import { groupBySlot, mealRoute, rowSummary, slotChange, slotOf, slotUpload, type Slot } from './mealSlots'

const row = (over: Partial<MealListItem>): MealListItem =>
  ({ id: 7, image_url: '', eaten_at: '2026-11-30T12:30:00+09:00', status: 'COMPLETED', food: null, portion: 1, nutrients: null, ...over }) as MealListItem
const FOOD = { id: 14, name: '육개장', model_label: '육개장' } as MealListItem['food']

describe('mealRoute (목록 행 → S-22·S-23)', () => {
  it('음식을 골랐으면 분류 상태와 상관없이 S-23', () => {
    expect(mealRoute(row({ food: FOOD }))).toBe('/records/meals/7/result')
    expect(mealRoute(row({ status: 'FAILED', food: FOOD }))).toBe('/records/meals/7/result') // 실패 뒤 직접 고름 (10-5)
  })
  it('음식을 안 골랐으면 S-22', () => {
    expect(mealRoute(row({}))).toBe('/records/meals/7')
    expect(mealRoute(row({ status: 'FAILED' }))).toBe('/records/meals/7')
    expect(mealRoute(row({ status: 'PROCESSING' }))).toBe('/records/meals/7')
  })
})

const kst = (date: string, hhmm: string) => new Date(`${date}T${hhmm}:00+09:00`)
const TODAY = '2026-12-16'

describe('slotUpload ("+ 기록" 칸으로 올릴 때 보낼 먹은 시각)', () => {
  it('지난 끼니는 그 날짜의 대표 시각이고, 목록에서 누른 끼니로 읽힘', () => {
    const cases: [Slot, string, string][] = [
      ['아침', '19:00', '2026-12-16T08:00:00+09:00'],
      ['점심', '19:00', '2026-12-16T12:30:00+09:00'],
      ['아침', '11:00', '2026-12-16T08:00:00+09:00'],
      ['점심', '16:00', '2026-12-16T12:30:00+09:00'],
    ]
    for (const [slot, now, eatenAt] of cases) {
      expect(slotUpload(TODAY, slot, kst(TODAY, now))).toEqual({ eatenAt })
      expect(slotOf(eatenAt)).toBe(slot)
    }
  })

  it('지금 끼니는 시각을 안 보냄 (대표 시각이 아직 미래면 서버가 422로 막음)', () => {
    const cases: [Slot, string][] = [
      ['아침', '07:00'],
      ['아침', '10:59'],
      ['점심', '11:00'],
      ['점심', '12:00'],
      ['점심', '15:59'],
      ['저녁', '16:00'],
      ['저녁', '17:00'],
    ]
    for (const [slot, now] of cases) expect(slotUpload(TODAY, slot, kst(TODAY, now))).toEqual({})
  })

  it('아직 안 온 끼니는 올리지 않고 언제부터 되는지 알려 줌', () => {
    const lunch = "점심은 오전 11시부터 기록할 수 있어요. 지금 먹은 식단은 '식단 사진 올리기'로 올려 주세요."
    const dinner = "저녁은 오후 4시부터 기록할 수 있어요. 지금 먹은 식단은 '식단 사진 올리기'로 올려 주세요."
    expect(slotUpload(TODAY, '점심', kst(TODAY, '10:59'))).toEqual({ blocked: lunch })
    expect(slotUpload(TODAY, '저녁', kst(TODAY, '09:00'))).toEqual({ blocked: dinner })
    expect(slotUpload(TODAY, '저녁', kst(TODAY, '15:59'))).toEqual({ blocked: dinner })
  })

  it('화면 날짜가 지난 날이면 지금이 몇 시든 그 날짜의 대표 시각 (자정을 넘겨 켜 둔 화면)', () => {
    const tomorrow = '2026-12-17'
    for (const now of ['00:00', '00:30', '08:30', '12:00', '19:00']) {
      expect(slotUpload(TODAY, '아침', kst(tomorrow, now))).toEqual({ eatenAt: '2026-12-16T08:00:00+09:00' })
      expect(slotUpload(TODAY, '점심', kst(tomorrow, now))).toEqual({ eatenAt: '2026-12-16T12:30:00+09:00' })
      expect(slotUpload(TODAY, '저녁', kst(tomorrow, now))).toEqual({ eatenAt: '2026-12-16T18:30:00+09:00' })
    }
  })

  it('자정 직후는 그날 아침으로 봄', () => {
    expect(slotUpload(TODAY, '아침', kst(TODAY, '00:30'))).toEqual({})
    expect(slotUpload(TODAY, '저녁', kst(TODAY, '00:30'))).toHaveProperty('blocked')
  })
})

describe('rowSummary (목록 행)', () => {
  it('같이 먹은 밥과 반찬 이름을 따로 주고, 없으면 null', () => {
    const extra_foods = [{ food_id: 30, name: '쌀밥', kcal: 332 }, { food_id: 41, name: '배추김치', kcal: 19 }]
    expect(rowSummary(row({ food: FOOD, extra_foods }))).toMatchObject({ title: '육개장 1인분', extras: '쌀밥, 배추김치' })
    expect(rowSummary(row({ food: FOOD })).extras).toBeNull()
  })
})

describe('groupBySlot (끼니별로 묶기)', () => {
  const at = (id: number, hhmm: string, kcal?: number | null) =>
    row({ id, eaten_at: `2026-11-30T${hhmm}:00+09:00`, ...(kcal !== undefined && { food: FOOD, nutrients: { kcal } as MealListItem['nutrients'] }) })

  it('기록이 없어도 아침, 점심, 저녁 순서로 셋 다 줌', () => {
    expect(groupBySlot([])).toEqual([
      { slot: '아침', items: [], kcal: undefined },
      { slot: '점심', items: [], kcal: undefined },
      { slot: '저녁', items: [], kcal: undefined },
    ])
  })

  it('먹은 시각의 끼니에 넣고, 같은 끼니 안에서는 받은 순서 그대로', () => {
    const groups = groupBySlot([at(3, '10:59'), at(1, '11:00'), at(2, '15:59'), at(4, '16:00')])
    expect(groups.map((group) => group.items.map((item) => item.id))).toEqual([[3], [1, 2], [4]])
  })

  it('열량은 음식을 고른 기록만 더함', () => {
    const [breakfast, lunch, dinner] = groupBySlot([at(1, '08:00', 0), at(2, '12:00', 126.4), at(3, '12:30', 300.2), at(4, '13:00'), at(5, '19:00')])
    expect(breakfast.kcal).toBe(0)
    expect(lunch.kcal).toBeCloseTo(426.6)
    expect(dinner.kcal).toBeUndefined() // 아직 안 고름
  })

  it('고른 기록의 열량 정보가 모두 없으면 null, 일부만 없으면 있는 값만 더함', () => {
    const [breakfast, lunch] = groupBySlot([at(1, '08:00', null), at(2, '12:00', null), at(3, '12:30', 300)])
    expect(breakfast.kcal).toBeNull()
    expect(lunch.kcal).toBe(300)
  })
})

describe('slotChange (저장한 기록의 끼니를 바꿀 때 보낼 먹은 시각)', () => {
  it('같은 끼니면 보낼 것이 없음 (실제 먹은 시각을 지킴)', () => {
    expect(slotChange(`${TODAY}T13:20:00+09:00`, '점심', kst(TODAY, '19:00'))).toEqual({})
    expect(slotChange(`${TODAY}T19:00:00+09:00`, '저녁', kst('2026-12-20', '09:00'))).toEqual({})
  })

  it('오늘의 지난 끼니는 대표 시각', () => {
    expect(slotChange(`${TODAY}T19:00:00+09:00`, '점심', kst(TODAY, '19:05'))).toEqual({ eatenAt: `${TODAY}T12:30:00+09:00` })
    expect(slotChange(`${TODAY}T11:00:00+09:00`, '아침', kst(TODAY, '11:00'))).toEqual({ eatenAt: `${TODAY}T08:00:00+09:00` })
  })

  it('오늘의 지금 끼니는 시작 시각 (기기 시계가 빨라도 서버가 미래로 보지 않게)', () => {
    const cases: [Slot, string, string][] = [
      ['점심', '11:00', '11:00'],
      ['점심', '15:59', '11:00'],
      ['저녁', '16:00', '16:00'],
      ['저녁', '18:31', '16:00'],
    ]
    for (const [slot, now, eatenAt] of cases) {
      expect(slotChange(`${TODAY}T08:00:00+09:00`, slot, kst(TODAY, now))).toEqual({ eatenAt: `${TODAY}T${eatenAt}:00+09:00` })
    }
  })

  it('오늘 아직 안 온 끼니로는 못 바꿈', () => {
    expect(slotChange(`${TODAY}T08:00:00+09:00`, '점심', kst(TODAY, '10:59'))).toHaveProperty('blocked')
    expect(slotChange(`${TODAY}T12:00:00+09:00`, '저녁', kst(TODAY, '15:59'))).toHaveProperty('blocked')
  })

  it('지난날 기록은 날짜를 지키고 어느 끼니로든 대표 시각 (자정 직후에도)', () => {
    for (const now of ['00:00', '00:30', '12:00']) {
      expect(slotChange(`${TODAY}T19:00:00+09:00`, '아침', kst('2026-12-17', now))).toEqual({ eatenAt: `${TODAY}T08:00:00+09:00` })
      expect(slotChange(`${TODAY}T08:00:00+09:00`, '저녁', kst('2026-12-17', now))).toEqual({ eatenAt: `${TODAY}T18:30:00+09:00` })
    }
  })

  it('보낸 시각은 고른 끼니로 읽히고 지금보다 미래가 아님', () => {
    const slots: Slot[] = ['아침', '점심', '저녁']
    for (const time of ['00:00', '08:00', '10:59', '11:00', '12:00', '15:59', '16:00', '18:00', '23:59']) {
      const now = kst(TODAY, time)
      for (const from of ['00:00', '12:30', '18:30']) {
        for (const slot of slots) {
          const { eatenAt } = slotChange(`${TODAY}T${from}:00+09:00`, slot, now)
          if (!eatenAt) continue
          expect(slotOf(eatenAt)).toBe(slot)
          expect(new Date(eatenAt).getTime()).toBeLessThanOrEqual(now.getTime())
        }
      }
    }
  })
})
