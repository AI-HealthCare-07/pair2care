// frontend/src/records/riskTrend.test.ts
// 위험도 추이 카드 규칙: 낮아졌을 때만 문구, 달라진 응답 문구, 주 이름

import { describe, expect, it } from 'vitest'
import type { TrendPoint, TrendSeries } from '../api/dashboard'
import type { ModelPredictionDetail } from '../api/predictions'
import { barPercent, CHANGE_TITLE, changedInputRows, changeNote, movedPrediction, healthAgeTrendText, MANAGED_TREND_NOTE, topTrendDisease, trendCardKind, trendSlots, weekLabel } from './riskTrend'

const point = (score: number, id: number): TrendPoint => ({
  week_start: '2026-11-16',
  score,
  level: 'CAUTION',
  prediction_id: id,
  criteria_level: null,
})

describe('movedPrediction (REQ-NFR-003)', () => {
  it('마지막이 직전과 다르면 그 예측 id와 막대 방향', () => {
    expect(movedPrediction([point(61, 1), point(58, 2)])).toEqual({ id: 2, change: 'DOWN' })
    expect(movedPrediction([point(50, 1), point(55, 2)])).toEqual({ id: 2, change: 'UP' })
    expect(movedPrediction([point(58, 1), point(58, 2)])).toBeNull() // 그대로
    expect(movedPrediction([point(50, 1)])).toBeNull() // 점 하나
  })
})

describe('changedInputRows (항목마다 한 줄, 12/4)', () => {
  it('숫자는 단위를 뒤에 한 번, 보기는 설문 문구로', () => {
    expect(
      changedInputRows([
        { feature: 'weight_kg', before: 80, after: 78.2 },
        { feature: 'alcohol_frequency', before: 5, after: 4 },
      ]),
    ).toEqual([
      { name: '체중', before: '80', after: '78.2kg' },
      { name: '술 마시는 횟수', before: '주 2~3회', after: '월 2~4회' },
    ])
  })

  it('모르는 항목은 건너뛰고, null은 "응답 없음"', () => {
    expect(changedInputRows([{ feature: 'sex', before: 1, after: 2 }])).toEqual([])
    expect(changedInputRows([{ feature: 'alcohol_amount', before: null, after: 1 }])).toEqual([
      { name: '한 번에 마시는 양', before: '응답 없음', after: '1~2잔' },
    ])
  })

  it('건너뛴 문항(비해당 8)은 숫자 대신 글로 (서버 display_text와 같은 글)', () => {
    expect(
      changedInputRows([
        { feature: 'alcohol_amount', before: 8, after: 1 },
        { feature: 'alcohol_frequency', before: 8, after: 4 },
        { feature: 'smoking_current', before: 2, after: 8 },
      ]),
    ).toEqual([
      { name: '한 번에 마시는 양', before: '최근 1년 안 마심', after: '1~2잔' },
      { name: '술 마시는 횟수', before: '마셔 본 적 없음', after: '월 2~4회' },
      { name: '일반담배', before: '가끔', after: '피운 적 없음' },
    ])
  })
})

describe('막대·주 이름', () => {
  it('막대는 최소 6%, 최대 100%', () => {
    expect(barPercent(0)).toBe(6)
    expect(barPercent(45)).toBe(45)
    expect(barPercent(120)).toBe(100)
  })

  it('주 이름은 그 주 월요일', () => {
    expect(weekLabel('2026-11-16')).toBe('11/16 주')
  })
})

describe('changeNote (api.md 5-3 previous.change, #147 리뷰)', () => {
  const detail = (
    change: 'UP' | 'DOWN' | 'SAME' | null,
    changes = [{ feature: 'weight_kg', before: 80, after: 78 }],
  ): ModelPredictionDetail => ({
    id: 3,
    disease: 'HYPERTENSION',
    level: 'CAUTION',
    model_version: 'hypertension_risk:v2',
    created_at: '2026-11-27T09:00:00+09:00',
    method: 'MODEL',
    score: 55,
    factors: [],
    changed_inputs: changes,
    previous: { id: 2, score: 60, level: 'CAUTION', created_at: '2026-11-26T09:00:00+09:00', comparable_score: 60, change },
    health_age: null,
  })
  const rows = [{ name: '체중', before: '80', after: '78kg' }]

  it('문구는 서버 _CHANGE_TITLE과 같은 글', () => {
    expect(CHANGE_TITLE).toEqual({ DOWN: '지난번보다 관리 지수가 낮아졌어요.', UP: '지난번보다 관리 지수가 높아졌어요.' })
  })

  it('change가 DOWN이면 낮아짐, UP이면 높아짐, 달라진 응답과 같이', () => {
    expect(changeNote(detail('DOWN'))).toEqual({ change: 'DOWN', rows })
    expect(changeNote(detail('UP'))).toEqual({ change: 'UP', rows })
  })

  it('SAME이나 null(모델 못 찾음), previous 없음, 달라진 응답 없음이면 문구 없음', () => {
    expect(changeNote(detail('SAME'))).toBeNull()
    expect(changeNote(detail(null))).toBeNull()
    expect(changeNote({ ...detail('DOWN'), previous: null, changed_inputs: null })).toBeNull()
    expect(changeNote(detail('DOWN', []))).toBeNull()
  })
})

describe('healthAgeTrendText (7-1 health_age, #214)', () => {
  const aged = (id: number, decade: number | null, out: 'BELOW' | 'ABOVE' | null = null): TrendPoint => ({
    ...point(50, id),
    health_age: { decade, actual_age: 52, out_of_range: out },
  })

  it('첫 점과 마지막 점이 다르면 "60대 → 50대 수준"', () => {
    expect(healthAgeTrendText([aged(1, 60), aged(2, 60), aged(3, 50)])).toBe('건강 나이 60대 → 50대 수준')
  })

  it('같으면 "그대로", 범위 밖 문구도 씀', () => {
    expect(healthAgeTrendText([aged(1, 50), aged(2, 50)])).toBe('건강 나이 50대 수준 그대로')
    expect(healthAgeTrendText([aged(1, null, 'ABOVE'), aged(2, 60)])).toBe('건강 나이 69세 초과 → 60대 수준')
  })

  it('건강 나이 없는 앞 점은 건너뛰고, 마지막 점이 없거나 한 점뿐이면 숨김', () => {
    expect(healthAgeTrendText([point(50, 1), aged(2, 60), aged(3, 50)])).toBe('건강 나이 60대 → 50대 수준')
    expect(healthAgeTrendText([aged(1, 60), point(50, 2)])).toBeNull() // 마지막 점 null
    expect(healthAgeTrendText([point(50, 1), aged(2, 50)])).toBeNull() // 한 점뿐
    expect(healthAgeTrendText([point(50, 1), point(50, 2)])).toBeNull() // #214 전 서버
  })
})

describe('trendCardKind (진단받은 질환은 추이 대신 관리 중 카드, 12/11 지연 님)', () => {
  const series = (managed: boolean, points: TrendPoint[]): TrendSeries => ({ disease: 'DIABETES', managed, points })
  it('관리 중이면 점이 없어도 MANAGED, 예측이 있으면 TREND, 둘 다 아니면 숨김', () => {
    expect(trendCardKind(series(true, []))).toBe('MANAGED')
    expect(trendCardKind(series(true, [point(40, 1)]))).toBe('MANAGED') // 예전 점이 남아 있어도 관리 중이 먼저
    expect(trendCardKind(series(false, [point(40, 1)]))).toBe('TREND')
    expect(trendCardKind(series(false, []))).toBeNull()
    expect(trendCardKind(undefined)).toBeNull()
  })
  it('관리 중 카드는 맨 위 맞춤 카드와 같은 말을 되풀이하지 않고 추이 자리의 역할을 말함 (#359 지연 님)', () => {
    expect(MANAGED_TREND_NOTE).toBe('관리 중인 질환이라 관리 지수 추이를 따로 계산하지 않아요.')
    expect(MANAGED_TREND_NOTE).not.toMatch(/진단|확정/) // 예측 화면 문구 규칙
  })
})

describe('trendSlots (최근 4주 칸 늘 4개, 12/18)', () => {
  const at = (week_start: string) => ({ week_start, score: 20, level: 'LOW', prediction_id: 1, criteria_level: null }) as TrendPoint

  it('이번 주만 예측이 있어도 칸은 4개, 앞 3주는 빈 칸', () => {
    const slots = trendSlots([at('2026-12-14')], '2026-12-18')
    expect(slots.map((s) => s.weekStart)).toEqual(['2026-11-23', '2026-11-30', '2026-12-07', '2026-12-14'])
    expect(slots.map((s) => s.point !== null)).toEqual([false, false, false, true])
  })

  it('예측이 없는 가운데 주도 빈 칸으로 남김', () => {
    const slots = trendSlots([at('2026-11-30'), at('2026-12-14')], '2026-12-20')
    expect(slots.map((s) => s.point !== null)).toEqual([false, true, false, true])
  })

  it('마지막 점이 이번 주보다 뒤여도 그 주까지 보여 줌', () => {
    expect(trendSlots([at('2026-12-21')], '2026-12-20').at(-1)?.point).not.toBeNull()
  })
})

it('맨 위 추이는 먼저 보여 줄 질환, 관리 중이면 막대가 있는 다른 질환', () => {
  const risk = (disease: 'DIABETES' | 'HYPERTENSION') => ({ disease, score: 60, level: 'HIGH' as const, created_at: '2026-12-26T09:00:00+09:00' })
  const latest_risk = [risk('DIABETES'), risk('HYPERTENSION')]
  expect(topTrendDisease({ priority_disease: 'HYPERTENSION', managed_diseases: [], latest_risk })).toBe('HYPERTENSION')
  expect(topTrendDisease({ priority_disease: 'DIABETES', managed_diseases: ['DIABETES'], latest_risk })).toBe('HYPERTENSION')
  expect(topTrendDisease({ priority_disease: 'DIABETES', managed_diseases: ['DIABETES', 'HYPERTENSION'], latest_risk })).toBeNull()
  expect(topTrendDisease({ priority_disease: null, managed_diseases: [], latest_risk })).toBeNull()
  // 관리 중이 아닌 질환이 최근 설문에서 계산되지 않았으면(임신, 나이 범위 밖) 지난 결과를 맨 위에 두지 않음
  expect(topTrendDisease({ priority_disease: 'DIABETES', managed_diseases: ['DIABETES'], latest_risk: [] })).toBeNull()
})
