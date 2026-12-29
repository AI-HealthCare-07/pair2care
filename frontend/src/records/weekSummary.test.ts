// frontend/src/records/weekSummary.test.ts
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { recordTypeOf } from './recordTypes'
import { averageText, compareQuestion, vsLastWeekLabel, weekCells } from './weekSummary'

const weight = recordTypeOf('weight')!

const bp = recordTypeOf('blood-pressure')!
const steps = recordTypeOf('steps')!
const alcohol = recordTypeOf('alcohol')!

describe('weekCells (M07 그래프 위 이번 주 요약)', () => {
  // 아래 기존 경우는 일요일(주가 다 참)로 고정. 진행 중인 주의 칸 이름은 마지막 경우에서
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date('2026-12-13T03:00:00Z')) // 일요일 12시 KST
  })
  afterEach(() => vi.useRealTimers())

  it('혈압은 평균을 정수로, 지난주보다는 수축기, 이완기 따로, 기록은 횟수', () => {
    const cells = weekCells(bp, {
      count: 4,
      avg_value: 131.2,
      avg_value2: 83.5,
      vs_last_week: { systolic: { direction: 'DOWN', difference: 3.5 }, diastolic: { direction: 'SAME', difference: 0 } },
    })
    expect(cells).toEqual([
      { label: '이번 주 평균', lines: ['131/84 mmHg'] },
      { label: '지난주보다', lines: ['수축기 ↓ 3.5', '이완기 같음'] },
      { label: '이번 주 기록', lines: ['4번'] },
    ])
  })

  it('걸음은 날 수, 음주는 합계로 비교', () => {
    expect(weekCells(steps, { days_logged: 3, avg_value: 6120, vs_last_week: { average: { direction: 'UP', difference: 820 } } })).toEqual([
      { label: '이번 주 평균', lines: ['6,120 보'] },
      { label: '지난주보다', lines: ['↑ 820 보'] },
      { label: '이번 주 기록', lines: ['3일'] },
    ])
    expect(weekCells(alcohol, { count: 2, avg_value: 1.5, total_value: 3, vs_last_week: { total: { direction: 'DOWN', difference: 2 } } })?.slice(0, 2)).toEqual([
      { label: '이번 주 합계', lines: ['3 잔'] },
      { label: '지난주보다', lines: ['↓ 2 잔'] },
    ])
  })

  it('지난주 기록이 없으면 안내, 배포 전 응답(vs_last_week 없음)이면 칸을 안 그림, 이번 주 기록이 없으면 null', () => {
    expect(weekCells(steps, { days_logged: 1, avg_value: 4000, vs_last_week: null })?.[1]).toEqual({ label: '지난주보다', lines: ['지난주 기록 없음'] })
    expect(weekCells(steps, { days_logged: 1, avg_value: 4000 })?.map((cell) => cell.label)).toEqual(['이번 주 평균', '이번 주 기록'])
    expect(weekCells(steps, undefined)).toBeNull()
  })

  it('진행 중인 주(KST)엔 지난주보다 칸 이름에 비교한 범위 : 월 "지난주 월요일보다", 화~토 "지난주 월~화보다", 일요일은 "지난주보다"', () => {
    const log = { days_logged: 1, avg_value: 4000, vs_last_week: null }
    expect(weekCells(steps, log, '2026-12-15')?.[1]).toEqual({ label: '지난주 월~화보다', lines: ['지난주 월~화 기록 없음'] })
    expect(weekCells(steps, log, '2026-12-14')?.[1].lines).toEqual(['지난주 월요일 기록 없음'])
    expect(vsLastWeekLabel('2026-12-14')).toBe('지난주 월요일보다')
    expect(vsLastWeekLabel('2026-12-19')).toBe('지난주 월~토보다')
    expect(vsLastWeekLabel('2026-12-13')).toBe('지난주보다')
    // 일요일 낮 KST로 고정한 기본값(todayKst)도 일요일로 봄
    expect(weekCells(steps, log)?.[1].label).toBe('지난주보다')
  })

  it('챗봇 칩 질문', () => {
    expect(compareQuestion(bp)).toBe('지난주랑 비교해서 이번 주 혈압 어땠어?')
  })
})

describe('averageText (그래프 아래 오늘 평균)', () => {
  it('이번 주 평균과 같은 반올림 : 혈압, 혈당, 걸음은 정수, 체중은 소수 한 자리 (12/22 QA, 오늘 평균 122.7과 이번 주 평균 122가 같은 카드에 섞임)', () => {
    expect(averageText(bp, 122.6667, 80)).toBe('123/80 mmHg')
    expect(averageText(steps, 6120.4, null)).toBe('6,120 보')
    expect(averageText(weight, 68.55, null)).toBe('68.6 kg')
  })
})
