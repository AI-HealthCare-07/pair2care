// frontend/src/prediction/compare.test.ts
// S-09 "지난번과 비교": 기록 탭과 같은 규칙(낮아졌을 때만 + 달라진 응답), 카드 순서, 5-3 실패·관리 중

import { describe, expect, it } from 'vitest'
import type { ModelPredictionDetail } from '../api/predictions'
import { CHANGE_TITLE } from '../records/riskTrend'
import { COMPARE_TITLE } from './labels'
import { compareGroups, isFirstResult } from './compare'
import type { DiseaseCard } from './view'

const result = (disease: 'HYPERTENSION' | 'DIABETES', id: number): DiseaseCard => ({
  kind: 'RESULT',
  disease,
  model: { id, disease, method: 'MODEL', score: 40, level: 'CAUTION', health_age: null, created_at: '2026-12-01T09:00:00+09:00' },
  checkup: null,
  lines: [],
  showAdvice: false,
  prompt: null,
})

const detail = (
  disease: 'HYPERTENSION' | 'DIABETES',
  score: number,
  previousScore: number | null,
  changes = [{ feature: 'weight_kg', before: 82, after: 78.5 }],
): ModelPredictionDetail => ({
  id: 1,
  disease,
  level: 'CAUTION',
  model_version: 'hypertension_risk:v2',
  created_at: '2026-12-01T09:00:00+09:00',
  method: 'MODEL',
  score,
  factors: [],
  changed_inputs: previousScore === null ? null : changes,
  previous:
    previousScore === null
      ? null
      : {
          id: 0,
          score: previousScore,
          level: 'CAUTION',
          created_at: '2026-11-24T09:00:00+09:00',
          comparable_score: previousScore,
          change: score > previousScore ? 'UP' : score < previousScore ? 'DOWN' : 'SAME',
        },
  health_age: null,
})

describe('compareGroups (S-09 지난번과 비교)', () => {
  it('문구는 기록 탭과 같은 상수, 제목은 "지난번과 비교" (12/1 성은 님)', () => {
    expect(CHANGE_TITLE.DOWN).toBe('지난번보다 관리 지수가 낮아졌어요.')
    expect(CHANGE_TITLE.UP).toBe('지난번보다 관리 지수가 높아졌어요.')
    expect(COMPARE_TITLE).toBe('지난번과 비교')
  })

  it('높아지거나 낮아진 질환, 카드 순서(고혈압 → 당뇨) 그대로', () => {
    const cards = [result('HYPERTENSION', 2), result('DIABETES', 1)]
    const rows = [{ name: '체중', before: '82', after: '78.5kg' }]
    expect(compareGroups(cards, [detail('HYPERTENSION', 41, 52), detail('DIABETES', 34, 30)])).toEqual([
      { disease: 'HYPERTENSION', change: 'DOWN', changes: rows },
      { disease: 'DIABETES', change: 'UP', changes: rows },
    ])
  })

  it('같거나(SAME) 이전 설문이 없으면 아무것도 없음 (REQ-NFR-003)', () => {
    const cards = [result('HYPERTENSION', 2)]
    expect(compareGroups(cards, [detail('HYPERTENSION', 41, 41)])).toEqual([])
    expect(compareGroups(cards, [detail('HYPERTENSION', 41, null)])).toEqual([])
  })

  it('바뀌었어도 달라진 응답이 없으면 문구 없음 (예: 모델 버전만 바뀜)', () => {
    expect(compareGroups([result('HYPERTENSION', 2)], [detail('HYPERTENSION', 41, 52, [])])).toEqual([])
  })

  it('5-3을 못 불러온 질환·관리 중 카드는 빠짐', () => {
    const managed: DiseaseCard = { kind: 'MANAGED', disease: 'DIABETES', lines: [] }
    expect(compareGroups([result('HYPERTENSION', 2), managed], [null, null])).toEqual([])
  })
})

describe('isFirstResult (화면 개선안 M04 처음 결과 안내)', () => {
  it('모든 결과에 지난 예측이 없으면 처음', () => {
    expect(isFirstResult([detail('HYPERTENSION', 40, null), detail('DIABETES', 30, null)])).toBe(true)
  })

  it('하나라도 지난 예측이 있거나 5-3을 못 불러왔으면 처음이라고 하지 않음', () => {
    expect(isFirstResult([detail('HYPERTENSION', 40, null), detail('DIABETES', 30, 35)])).toBe(false)
    expect(isFirstResult([detail('HYPERTENSION', 40, null), null])).toBe(false)
    expect(isFirstResult([])).toBe(false)
  })
})
