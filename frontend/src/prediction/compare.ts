// frontend/src/prediction/compare.ts
// S-09 "지난번과 비교" (S-11 재설문 뒤 결과 화면, wireframe.md S-11·api.md 5-3) — 순수 함수
//  - 기록 탭 추이 카드와 같은 규칙(records/riskTrend.ts changeNote): 5-3 previous.change가 UP, DOWN일 때만
//    "높아졌어요", "낮아졌어요"를 달라진 응답과 같이 (REQ-NFR-003, api.md 5-3). SAME이나 null이면 아무 말도 안 함
//  - 달라진 응답은 서버가 그 질환 점수에 들어가는 값만 줌 (#223) → 화면은 거르지 않음
//  - 5-3은 PredictionPage가 요인 때문에 이미 부르므로 새 호출 없음

import type { Disease, PredictionDetail } from '../api/predictions'
import { changeNote, type ChangeRow, type ScoreChange } from '../records/riskTrend'
import type { DiseaseCard } from './view'

export interface CompareGroup {
  disease: Disease
  change: ScoreChange
  changes: ChangeRow[] // 항목마다 한 줄 (체중 | 80 → 78.2kg)
}

/**
 * 결과 카드 순서(고혈압 → 당뇨) 그대로, 높아지거나 낮아진 질환만. 5-3을 못 불러온 질환·관리 중 카드는 빠짐
 * ⚠️ `details[i]`는 `cards[i]`의 5-3 응답(못 불러왔으면 null)이라 **두 배열의 순서·길이가 같아야** 함.
 *    PredictionPage `loadDetails`가 RESULT 카드만 걸러 같은 배열로 5-3을 불러 넘김 (관리 중 카드가 섞인 전체 카드를 넘기면 질환이 어긋남)
 */
/** 결과 카드 모두 5-3을 불러왔고 그중 지난 예측이 하나도 없으면 처음 계산한 결과 (못 불러온 카드가 있으면 처음이라고 하지 않음) */
export function isFirstResult(details: (PredictionDetail | null)[]): boolean {
  return details.length > 0 && details.every((detail) => detail !== null && detail.previous === null)
}

export function compareGroups(cards: DiseaseCard[], details: (PredictionDetail | null)[]): CompareGroup[] {
  return cards.flatMap((card, i) => {
    if (card.kind !== 'RESULT') return []
    const detail = details[i]
    const note = detail ? changeNote(detail) : null
    return note ? [{ disease: card.disease, change: note.change, changes: note.rows }] : []
  })
}
