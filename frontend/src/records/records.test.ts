// frontend/src/records/records.test.ts
// 기록 탭 규칙: 항목 주소·값 문구·입력칸 숫자 읽기, 그래프 좌표, 서울 시각

import { describe, expect, it } from 'vitest'
import type { HealthLog } from '../api/healthLogs'
import {
  DEFAULT_RECORD_KIND,
  formatLogValue,
  isSevereBloodPressure,
  impossibleValueText,
  isUnusualValue,
  glucoseAlert,
  parseFieldValue,
  RECORD_TYPES,
  recordTypeOf,
} from './recordTypes'
import {
  changedFields,
  chartLines,
  chartTicks,
  dayPosition,
  isTodayKst,
  logTimeLabel,
  nowInSeoulInput,
  recentRange,
  RECORD_CARD_ID,
  tabScrollStep,
  toRecordCard,
  unusualLogsByDay,
} from './recordView'

describe('recordTypes', () => {
  it('탭 순서는 Figma M07 (혈압·혈당·체중·걸음·운동·음주), 기본은 혈압', () => {
    expect(RECORD_TYPES.map((type) => type.tab)).toEqual(['혈압', '혈당', '체중', '걸음', '운동', '음주'])
    expect(DEFAULT_RECORD_KIND).toBe('blood-pressure')
    expect(recordTypeOf('meals')).toBeUndefined() // 식단은 MealsPage
  })

  it('혈압만 두 칸, 체중·음주만 소수 (api.md 6-0)', () => {
    expect(RECORD_TYPES.filter((type) => type.fields.length === 2).map((type) => type.logType)).toEqual(['BLOOD_PRESSURE'])
    const decimals = RECORD_TYPES.filter((type) => type.fields.some((field) => field.decimal)).map((type) => type.logType)
    expect(decimals).toEqual(['WEIGHT', 'ALCOHOL'])
  })

  it('값 문구', () => {
    expect(formatLogValue(recordTypeOf('blood-pressure')!, 132, 84)).toBe('132/84 mmHg')
    expect(formatLogValue(recordTypeOf('weight')!, 68.5, null)).toBe('68.5 kg')
  })

  it('입력칸 읽기: 빈칸·글자는 null, 공백은 무시', () => {
    expect(parseFieldValue(' 128 ')).toBe(128)
    expect(parseFieldValue('68.5')).toBe(68.5)
    expect(parseFieldValue('')).toBeNull()
    expect(parseFieldValue('abc')).toBeNull()
  })
})

describe('chartLines', () => {
  it('두 줄을 같은 눈금으로 (큰 값이 위), x는 날짜 위치', () => {
    const [systolic, diastolic] = chartLines(
      [
        [{ x: 0, y: 140 }, { x: 1, y: 120 }],
        [{ x: 0, y: 90 }, { x: 1, y: 80 }],
      ],
      100,
      100,
      0,
    )
    expect(systolic).toBe('0,0 100,33.3')
    expect(diastolic).toBe('0,83.3 100,100')
  })

  it('같은 값이면 가운데 높이, 기록이 없으면 빈 줄', () => {
    expect(chartLines([[{ x: 0.5, y: 70 }]], 100, 60, 0)).toEqual(['50,30'])
    expect(chartLines([[]], 100, 60)).toEqual([''])
  })
})

describe('chartTicks (세로축, 데모 점검 6번)', () => {
  it('두 줄을 합친 최댓값·가운데·최솟값, 위에서 아래', () => {
    expect(chartTicks([[{ x: 0, y: 138 }, { x: 1, y: 128 }], [{ x: 0, y: 88 }, { x: 1, y: 82 }]])).toEqual(['138', '110', '82'])
  })
  it('소수는 첫째 자리, 값이 하나면 하나, 없으면 빈 배열', () => {
    expect(chartTicks([[{ x: 0, y: 62.4 }, { x: 1, y: 61.9 }]])).toEqual(['62.4', '62.2', '61.9'])
    expect(chartTicks([[{ x: 0, y: 64.6 }, { x: 1, y: 64.3 }]])).toEqual(['64.6', '64.5', '64.3']) // float 오차 없이 0.05 올림
    expect(chartTicks([[{ x: 0, y: 70 }]])).toEqual(['70'])
    expect(chartTicks([[]])).toEqual([])
  })
  it('혈압, 혈당, 걸음은 평균 칸처럼 정수 (12/22 QA, 122.7과 101.4)', () => {
    expect(chartTicks([[{ x: 0, y: 122.6667 }], [{ x: 0, y: 80 }]], true)).toEqual(['123', '101', '80'])
  })
  it('범위가 좁아 같은 숫자가 되는 눈금은 한 번만 (#574 현영 리뷰)', () => {
    expect(chartTicks([[{ x: 0, y: 98 }, { x: 1, y: 99 }]], true)).toEqual(['99', '98'])
    expect(chartTicks([[{ x: 0, y: 98.6 }, { x: 1, y: 98.7 }]], true)).toEqual(['99'])
    expect(chartTicks([[{ x: 0, y: 64.2 }, { x: 1, y: 64.3 }]])).toEqual(['64.3', '64.2'])
    expect(chartTicks([[{ x: 0, y: 98 }, { x: 1, y: 100 }]], true)).toEqual(['100', '99', '98'])
  })
})

describe('dayPosition (빠진 날은 간격이 벌어짐, #139 리뷰)', () => {
  it('시작일 0, 13일째 1, 그 사이는 비율', () => {
    expect(dayPosition('2026-11-13', '2026-11-13')).toBe(0)
    expect(dayPosition('2026-11-26', '2026-11-13')).toBe(1)
    expect(dayPosition('2026-11-19', '2026-11-13')).toBeCloseTo(6 / 13)
  })
})

describe('서울 시각', () => {
  it('목록 시각: UTC 밤이어도 서울 날짜', () => {
    expect(logTimeLabel('2026-11-18T22:40:00Z')).toBe('11월 19일 07:40')
  })

  it('입력칸 기본값은 서울 지금 (datetime-local 형식)', () => {
    expect(nowInSeoulInput(new Date('2026-11-18T22:40:00Z'))).toBe('2026-11-19T07:40')
  })
})

describe('isSevereBloodPressure', () => {
  it('수축기 180 이상 또는 이완기 120 이상이면 응급 안내 (검진 SEVERE와 같은 경계)', () => {
    expect(isSevereBloodPressure('BLOOD_PRESSURE', 180, 90)).toBe(true)
    expect(isSevereBloodPressure('BLOOD_PRESSURE', 150, 120)).toBe(true)
    expect(isSevereBloodPressure('BLOOD_PRESSURE', 179, 119)).toBe(false)
  })

  it('혈압이 아닌 기록은 값이 커도 안내 없음', () => {
    expect(isSevereBloodPressure('BLOOD_GLUCOSE', 250)).toBe(false)
  })
})

describe('isUnusualValue (평소 범위를 크게 벗어난 값, 멘토링 8번)', () => {
  it('혈당은 70 미만, 300 이상', () => {
    expect(isUnusualValue('BLOOD_GLUCOSE', 'value', 400)).toBe(true)
    expect(isUnusualValue('BLOOD_GLUCOSE', 'value', 300)).toBe(true)
    expect(isUnusualValue('BLOOD_GLUCOSE', 'value', 299)).toBe(false)
    expect(isUnusualValue('BLOOD_GLUCOSE', 'value', 70)).toBe(false)
    expect(isUnusualValue('BLOOD_GLUCOSE', 'value', 69)).toBe(true)
  })

  it('혈압은 수축기 90 미만 180 이상, 이완기 60 미만 120 이상', () => {
    expect(isUnusualValue('BLOOD_PRESSURE', 'value', 180)).toBe(true)
    expect(isUnusualValue('BLOOD_PRESSURE', 'value', 132)).toBe(false)
    expect(isUnusualValue('BLOOD_PRESSURE', 'value2', 120)).toBe(true)
    expect(isUnusualValue('BLOOD_PRESSURE', 'value2', 59)).toBe(true)
    expect(isUnusualValue('BLOOD_PRESSURE', 'value2', 84)).toBe(false)
  })

  it('기준이 없는 항목은 안 봄', () => {
    expect(isUnusualValue('WEIGHT', 'value', 300)).toBe(false)
    expect(isUnusualValue('STEPS', 'value', 100000)).toBe(false)
  })
})

describe('unusualLogsByDay (하루 평균에 가려지는 원래 기록, #349 리뷰)', () => {
  const log = (id: number, measuredAt: string, value: number, value2: number | null = null): HealthLog => ({
    id,
    log_type: value2 === null ? 'BLOOD_GLUCOSE' : 'BLOOD_PRESSURE',
    value,
    value2,
    unit: null,
    memo: null,
    measured_at: measuredAt,
  })

  it('같은 날 400과 100이면 평균은 250이어도 400 기록이 잡힘', () => {
    const logs = [log(1, '2026-12-10T08:00:00+09:00', 100), log(2, '2026-12-10T20:00:00+09:00', 400)]
    expect(unusualLogsByDay(logs, 'BLOOD_GLUCOSE').get('2026-12-10')?.value).toBe(400)
  })

  it('하루에 여럿이면 가장 벗어난 기록, 서울 날짜 기준 (UTC 전날 밤도 서울 다음 날)', () => {
    const logs = [log(1, '2026-12-09T16:00:00Z', 320), log(2, '2026-12-10T09:00:00+09:00', 50), log(3, '2026-12-10T12:00:00+09:00', 120)]
    const byDay = unusualLogsByDay(logs, 'BLOOD_GLUCOSE')
    expect([...byDay.keys()]).toEqual(['2026-12-10'])
    expect(byDay.get('2026-12-10')?.value).toBe(320) // 320은 300보다 21 위, 50은 70보다 20 아래
  })

  it('이완기 값이 없는 혈압 기록은 이완기로 판정하지 않음 (#349 성은 리뷰)', () => {
    expect(unusualLogsByDay([log(1, '2026-12-10T08:00:00+09:00', 132, null)], 'BLOOD_PRESSURE').size).toBe(0)
    expect(unusualLogsByDay([log(1, '2026-12-10T08:00:00+09:00', 132, 125)], 'BLOOD_PRESSURE').size).toBe(1)
  })
})

describe('glucoseAlert (저장 뒤 안내 카드, #349 성은 리뷰)', () => {
  it('혈당 300 이상은 high, 70 미만은 low', () => {
    expect(glucoseAlert('BLOOD_GLUCOSE', 300)).toBe('high')
    expect(glucoseAlert('BLOOD_GLUCOSE', 299)).toBe(null)
    expect(glucoseAlert('BLOOD_GLUCOSE', 70)).toBe(null)
    expect(glucoseAlert('BLOOD_GLUCOSE', 69)).toBe('low')
    expect(glucoseAlert('BLOOD_PRESSURE', 400)).toBe(null)
  })
})

describe('impossibleValueText (서버가 422로 막는 값은 확인 창 없이 바로 막음, 12/15 현지 E2E)', () => {
  it('수축기가 이완기보다 낮거나 같으면 막음', () => {
    expect(impossibleValueText('BLOOD_PRESSURE', 70, 120)).toBe('수축기 혈압(높은 값)이 이완기 혈압(낮은 값)보다 커야 해요.')
    expect(impossibleValueText('BLOOD_PRESSURE', 90, 90)).not.toBeNull()
  })

  it('서버 범위 밖이면 그 칸의 범위를 알려 줌', () => {
    expect(impossibleValueText('BLOOD_PRESSURE', 9999, -5)).toBe('수축기 혈압은 60~260 사이로 입력해 주세요.')
    expect(impossibleValueText('BLOOD_PRESSURE', 130, -5)).toBe('이완기 혈압은 30~160 사이로 입력해 주세요.')
    expect(impossibleValueText('BLOOD_GLUCOSE', 700)).toBe('혈당은 40~600 사이로 입력해 주세요.')
  })

  it('소수는 서버처럼 정수로 입력하라고 막음 (#425 현지 리뷰 : 185.5가 확인 창부터 뜸)', () => {
    expect(impossibleValueText('BLOOD_PRESSURE', 185.5, 90)).toBe('수축기 혈압은 정수로 입력해 주세요.')
    expect(impossibleValueText('BLOOD_PRESSURE', 130, 85.5)).toBe('이완기 혈압은 정수로 입력해 주세요.')
    expect(impossibleValueText('BLOOD_GLUCOSE', 105.2)).toBe('혈당은 정수로 입력해 주세요.')
    expect(impossibleValueText('BLOOD_PRESSURE', 999.5, 85.5)).toBe('수축기 혈압은 60~260 사이로 입력해 주세요.') // 범위가 먼저
    expect(impossibleValueText('BLOOD_PRESSURE', 132.0, 85)).toBeNull()
  })

  it('경계값과 평소 범위를 벗어난 값(확인 창 대상)은 막지 않음', () => {
    expect(impossibleValueText('BLOOD_PRESSURE', 260, 160)).toBeNull()
    expect(impossibleValueText('BLOOD_PRESSURE', 190, 125)).toBeNull()
    expect(impossibleValueText('BLOOD_GLUCOSE', 40)).toBeNull()
    expect(impossibleValueText('WEIGHT', 70)).toBeNull()
  })
})

describe('tabScrollStep (기록 항목 탭 ‹ › 버튼, 12/15 팀 의견)', () => {
  it('보이는 폭의 60%만큼, 왼쪽은 음수', () => {
    expect(tabScrollStep('right', 300)).toBe(180)
    expect(tabScrollStep('left', 300)).toBe(-180)
  })
})

describe('toRecordCard (맨 위 카드 "○○ 기록 보기" → 아래 기록 카드로, 12/15 성은 배포 점검)', () => {
  it('같은 주소에 기록 카드 id를 hash로 붙임 (ScrollRestoration이 그 카드로 내려감)', () => {
    expect(toRecordCard('/records/blood-glucose')).toEqual({ pathname: '/records/blood-glucose', hash: `#${RECORD_CARD_ID}` })
  })
})

describe('isTodayKst', () => {
  const today = '2027-01-01'

  it('자정 직전과 자정을 서울 날짜로 구분함', () => {
    expect(isTodayKst('2026-12-31T14:59:59.999Z', today)).toBe(false)
    expect(isTodayKst('2026-12-31T15:00:00Z', today)).toBe(true)
    expect(isTodayKst('2027-01-01T23:59:59+09:00', today)).toBe(true)
    expect(isTodayKst('2027-01-02T00:00:00+09:00', today)).toBe(false)
  })

  it('해가 바뀌어도 조회 기간은 오늘을 포함한 14일임', () => {
    expect(recentRange(today)).toEqual({ from: '2026-12-19', to: today })
  })

  it('그래프의 날짜는 이미 서울 기준이므로 그대로 비교함', () => {
    expect(isTodayKst('2026-12-31', today)).toBe(false)
    expect(isTodayKst(today, today)).toBe(true)
    expect(isTodayKst('2027-01-02', today)).toBe(false)
  })
})

describe('기록 고치기에서 보낼 값 (changedFields)', () => {
  const log: HealthLog = { id: 9, log_type: 'BLOOD_PRESSURE', value: 138, value2: 84, unit: 'mmHg', measured_at: '2026-12-26T07:40:35+09:00', memo: '아침 약 먹기 전' }
  const same = { value: 138, value2: 84, measuredAt: '2026-12-26T07:40', memo: '아침 약 먹기 전' }
  it('바뀐 칸만 보내고, 하나도 안 바뀌었으면 null (시각의 초가 달라도 같은 것)', () => {
    expect(changedFields(log, same)).toBeNull()
    expect(changedFields(log, { ...same, value: 128 })).toEqual({ value: 128 })
    expect(changedFields(log, { ...same, value2: 80 })).toEqual({ value2: 80 })
    expect(changedFields(log, { ...same, measuredAt: '2026-12-25T21:10' })).toEqual({ measured_at: '2026-12-25T21:10' })
  })
  it('메모를 비우면 null로 보내서 지움. 원래 없던 메모는 그대로', () => {
    expect(changedFields(log, { ...same, memo: '' })).toEqual({ memo: null })
    expect(changedFields({ ...log, memo: null }, { ...same, memo: '' })).toBeNull()
  })
  it('메모 앞뒤 공백은 고친 메모에서만 지움. 안 건드린 메모는 보내지 않음 (#670 CodeRabbit)', () => {
    expect(changedFields({ ...log, memo: ' 아침 약 ' }, { ...same, memo: ' 아침 약 ' })).toBeNull()
    expect(changedFields(log, { ...same, memo: '아침 약 먹기 전 ' })).toBeNull()
    expect(changedFields(log, { ...same, memo: ' 저녁 약 ' })).toEqual({ memo: '저녁 약' })
  })
  it('한 칸짜리 기록에는 두 번째 값을 보내지 않음', () => {
    const weight: HealthLog = { ...log, log_type: 'WEIGHT', value: 68.5, value2: null }
    expect(changedFields(weight, { ...same, value: 68, value2: undefined })).toEqual({ value: 68 })
  })
})
