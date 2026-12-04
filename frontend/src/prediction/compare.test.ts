// frontend/src/prediction/compare.test.ts
// S-09 "지난번과 비교": 기록 탭과 같은 규칙(낮아졌을 때만 + 달라진 응답), 카드 순서, 5-3 실패·관리 중

import { describe, expect, it } from 'vitest'
import type { ModelPredictionDetail } from '../api/predictions'
import { DROP_TITLE } from '../records/riskTrend'
import { COMPARE_TITLE } from './labels'
import { compareGroups } from './compare'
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
  previous: previousScore === null ? null : { id: 0, score: previousScore, level: 'CAUTION', created_at: '2026-11-24T09:00:00+09:00' },
  health_age: null,
})

describe('compareGroups (S-09 지난번과 비교)', () => {
  it('문구는 기록 탭과 같은 상수, 제목은 "지난번과 비교" (12/1 성은 님)', () => {
    expect(DROP_TITLE).toBe('지난번보다 위험도가 낮아졌어요.')
    expect(COMPARE_TITLE).toBe('지난번과 비교')
  })

  it('낮아진 질환만, 카드 순서(고혈압 → 당뇨) 그대로', () => {
    const cards = [result('HYPERTENSION', 2), result('DIABETES', 1)]
    expect(compareGroups(cards, [detail('HYPERTENSION', 41, 52), detail('DIABETES', 30, 35)])).toEqual([
      { disease: 'HYPERTENSION', changes: [{ name: '체중', before: '82', after: '78.5kg' }] },
      { disease: 'DIABETES', changes: [{ name: '체중', before: '82', after: '78.5kg' }] },
    ])
    expect(compareGroups(cards, [detail('HYPERTENSION', 41, 52), detail('DIABETES', 34, 30)])).toEqual([
      { disease: 'HYPERTENSION', changes: [{ name: '체중', before: '82', after: '78.5kg' }] },
    ])
  })

  it('같거나 높아졌거나 이전 설문이 없으면 아무것도 없음 (REQ-NFR-003)', () => {
    const cards = [result('HYPERTENSION', 2)]
    expect(compareGroups(cards, [detail('HYPERTENSION', 41, 41)])).toEqual([])
    expect(compareGroups(cards, [detail('HYPERTENSION', 45, 41)])).toEqual([])
    expect(compareGroups(cards, [detail('HYPERTENSION', 41, null)])).toEqual([])
  })

  it('낮아졌어도 달라진 응답이 없으면 문구 없음 (예: 모델 버전만 바뀜)', () => {
    expect(compareGroups([result('HYPERTENSION', 2)], [detail('HYPERTENSION', 41, 52, [])])).toEqual([])
  })

  it('5-3을 못 불러온 질환·관리 중 카드는 빠짐', () => {
    const managed: DiseaseCard = { kind: 'MANAGED', disease: 'DIABETES', lines: [] }
    expect(compareGroups([result('HYPERTENSION', 2), managed], [null, null])).toEqual([])
  })
})
