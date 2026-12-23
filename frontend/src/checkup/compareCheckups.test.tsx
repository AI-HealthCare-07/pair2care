// S-09 "지난 검진과 비교" (가상 수치)
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import type { CheckupRecord } from '../api/checkups'
import CheckupCompareCard from '../components/prediction/CheckupCompareCard'
import { compareCheckups } from './compareCheckups'

const record = (id: number, checkedOn: string, values: Partial<CheckupRecord>): CheckupRecord => ({
  systolic_bp: null,
  diastolic_bp: null,
  fasting_glucose: null,
  waist_cm: null,
  triglyceride: null,
  hdl_cholesterol: null,
  hba1c: null,
  ...values,
  id,
  checked_on: checkedOn,
})

describe('지난 검진과 비교', () => {
  it('두 번 다 넣은 수치만 나란히', () => {
    const records = [record(2, '2026-05-12', { systolic_bp: 128, fasting_glucose: 104, hba1c: 5.6 }), record(1, '2025-05-10', { systolic_bp: 134, fasting_glucose: 108, waist_cm: 91 })]
    expect(compareCheckups(records, '2026-05-12')).toEqual({
      before: '2025-05-10',
      after: '2026-05-12',
      rows: [
        { name: '수축기 혈압', before: '134', after: '128mmHg' },
        { name: '공복혈당', before: '108', after: '104mg/dL' },
      ],
    })
  })

  it('같은 날 검진은 합치고(나중에 넣은 값 먼저) 앞 날짜와 비교', () => {
    const records = [
      record(3, '2026-05-12', { systolic_bp: 126 }),
      record(2, '2026-05-12', { systolic_bp: 128, waist_cm: 88 }),
      record(1, '2025-05-10', { systolic_bp: 134, waist_cm: 91.5 }),
    ]
    expect(compareCheckups(records, '2026-05-12')?.rows).toEqual([
      { name: '수축기 혈압', before: '134', after: '126mmHg' },
      { name: '허리둘레', before: '91.5', after: '88cm' },
    ])
  })

  it('첫 검진, 같은 날 검진뿐, 겹치는 수치가 없으면 비교하지 않음', () => {
    expect(compareCheckups([], '2026-05-12')).toBeNull()
    expect(compareCheckups([record(1, '2026-05-12', { systolic_bp: 128 })], '2026-05-12')).toBeNull()
    expect(compareCheckups([record(2, '2026-05-12', { systolic_bp: 128 }), record(1, '2026-05-12', { systolic_bp: 134 })], '2026-05-12')).toBeNull()
    expect(compareCheckups([record(2, '2026-05-12', { systolic_bp: 128 }), record(1, '2025-05-10', { waist_cm: 91 })], '2026-05-12')).toBeNull()
  })

  it('옛날 검진을 나중에 넣으면 방금 넣은 검진과 그 앞 검진을 비교 (#620 리뷰)', () => {
    const records = [
      record(1, '2026-05-12', { systolic_bp: 128 }),
      record(2, '2025-05-10', { systolic_bp: 134 }),
      record(4, '2023-04-20', { systolic_bp: 131 }),
      record(3, '2021-04-02', { systolic_bp: 126 }),
    ]
    expect(compareCheckups(records, '2023-04-20')).toEqual({
      before: '2021-04-02',
      after: '2023-04-20',
      rows: [{ name: '수축기 혈압', before: '126', after: '131mmHg' }],
    })
    expect(compareCheckups(records.slice(0, 3), '2023-04-20')).toBeNull() // 그보다 앞 검진이 없으면 카드를 안 보여 줌
  })

  it('카드는 날짜와 수치만 보여 주고 평가하는 말이 없음 (REQ-NFR-003)', () => {
    const html = renderToStaticMarkup(
      <CheckupCompareCard comparison={{ before: '2025-05-10', after: '2026-05-12', rows: [{ name: '수축기 혈압', before: '134', after: '128mmHg' }] }} />,
    )
    expect(html).toContain('지난 검진과 비교')
    expect(html).toContain('2025.05.10')
    expect(html).toContain('2026.05.12')
    expect(html).toContain('128mmHg')
    expect(html).not.toMatch(/좋아|나빠|개선|달라진 응답|위험도|진단/)
  })
})
