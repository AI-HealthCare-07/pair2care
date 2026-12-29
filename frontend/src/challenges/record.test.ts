// frontend/src/challenges/record.test.ts
// 근거: api.md 8-9 상세(starts_on, ends_on, my_checks), 12/10 상세에 기간, 설정, 기록 추가
import { describe, expect, it } from 'vitest'
import { periodText, recordWeeks } from './record'

describe('periodText', () => {
  it('진행 중이면 며칠째, 끝나는 날 없으면 시작한 지', () => {
    expect(periodText('2026-11-23', '2026-12-20', '2026-12-10')).toEqual({ range: '11월 23일 ~ 12월 20일', where: '28일 중 18일째예요.' })
    expect(periodText('2026-11-23', null, '2026-11-23').where).toBe('시작한 지 1일째예요.')
  })

  it('끝났거나 시작 전', () => {
    expect(periodText('2026-11-23', '2026-12-06', '2026-12-10').where).toBe('12월 6일에 끝난 챌린지예요.')
    expect(periodText('2026-12-14', null, '2026-12-10').where).toBe('12월 14일에 시작해요.')
  })

  it('오늘 직접 끝냈으면 진행 중이 아니라 끝난 챌린지 (현지 #362)', () => {
    expect(periodText('2026-11-23', '2026-12-11', '2026-12-11', true).where).toBe('12월 11일에 끝난 챌린지예요.')
    expect(periodText('2026-11-23', '2026-12-11', '2026-12-11').where).toBe('19일 중 19일째예요.')
  })

  it('시작하기 전에 끝냈으면 기간을 거꾸로 쓰지 않음 (#354)', () => {
    expect(periodText('2026-12-20', '2026-12-11', '2026-12-11', true)).toEqual({ range: '시작 전에 끝남', where: '시작하기 전에 끝낸 챌린지예요.' })
  })
})

describe('recordWeeks', () => {
  it('시작 주부터 이번 주까지, 최신 주가 위, 기간 밖 날은 빼고 셈', () => {
    // 11/25(수) 시작, 오늘 12/10(목)
    const weeks = recordWeeks('2026-11-25', null, ['2026-11-24', '2026-11-25', '2026-11-27', '2026-12-08'], 2, '2026-12-10')
    expect(weeks.map((week) => week.weekStart)).toEqual(['2026-12-07', '2026-11-30', '2026-11-23'])
    const first = weeks[2]
    expect(first.days[1]).toEqual({ date: '2026-11-24', isChecked: true, isInPeriod: false }) // 시작 전날 체크는 안 셈
    expect(first.checked).toBe(2)
    expect(first.isMet).toBe(true)
    expect(weeks[0].days[4].isInPeriod).toBe(false) // 12/11(금)은 아직
  })

  it('끝난 챌린지는 종료 주까지만, 시작 전이면 빈 목록', () => {
    expect(recordWeeks('2026-11-23', '2026-11-29', [], 3, '2026-12-10')).toHaveLength(1)
    expect(recordWeeks('2026-12-14', null, [], 3, '2026-12-10')).toEqual([])
  })
})
