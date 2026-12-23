// frontend/src/checkup/compareCheckups.ts
// S-09 "지난 검진과 비교" : 가장 최근 검진 날짜와 바로 앞 검진 날짜를 나란히 (api.md 4-2 목록으로 화면에서 계산)
//  - 두 번 다 넣은 수치만. 좋아졌다, 나빠졌다는 말은 하지 않고 숫자만 보여 줌 (REQ-NFR-003)
//  - 같은 날 검진은 한 번으로 합침 (결과지를 나눠 넣는 경우). 같은 칸이 둘이면 나중에 넣은 값
import type { CheckupRecord } from '../api/checkups'
import type { ChangeRow } from '../records/riskTrend'
import { CHECKUP_FIELDS, type CheckupKey } from './checkupFields'

export interface CheckupComparison {
  before: string // 앞 검진 날짜 (YYYY-MM-DD)
  after: string
  rows: ChangeRow[]
}

/** 목록은 날짜 최신순, 같은 날이면 나중에 넣은 것 먼저 (4-2) → 처음 나온 값이 나중에 넣은 값 */
function valueOn(records: CheckupRecord[], day: string, key: CheckupKey): number | null {
  return records.find((record) => record.checked_on === day && record[key] !== null)?.[key] ?? null
}

/** 견줄 검진이 없거나 둘 다 넣은 수치가 없으면 null */
export function compareCheckups(records: CheckupRecord[]): CheckupComparison | null {
  const [after, before] = [...new Set(records.map((record) => record.checked_on))]
  if (!after || !before) return null
  const rows = CHECKUP_FIELDS.flatMap(({ key, label, unit }) => {
    const [previous, current] = [valueOn(records, before, key), valueOn(records, after, key)]
    return previous === null || current === null ? [] : [{ name: label, before: `${previous}`, after: `${current}${unit}` }]
  })
  return rows.length > 0 ? { before, after, rows } : null
}
