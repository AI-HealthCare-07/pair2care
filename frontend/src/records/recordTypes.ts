// frontend/src/records/recordTypes.ts
// 기록 탭(S-19, Figma M07)의 항목 7개: 주소 조각(kind) ↔ 서버 log_type ↔ 화면 문구·입력칸
// 값 범위·소수점 검사는 서버가 함 (api.md 6-0, 400 문구를 그대로 보여 줌) → 여기선 입력칸 모양만 정함

import type { DailyLogType } from '../api/healthLogs'
import type { Disease } from '../api/predictions'

export interface RecordField {
  key: 'value' | 'value2'
  label: string // "수축기 혈압 (mmHg)"
  placeholder: string // "예: 128"
  decimal: boolean // 소수 첫째 자리까지 받는 항목 (체중·음주, api.md 6-0)
}

export interface RecordType {
  kind: string // 주소: /records/<kind>
  logType: DailyLogType
  tab: string // 탭 이름
  title: string // 카드·입력 화면 제목에 쓰는 이름 ("혈압")
  unit: string // 목록에 붙이는 단위
  fields: RecordField[]
  hint?: string // 입력 화면 제목 아래 안내
  trendDisease?: Disease // 이 탭 아래 위험도 추이 카드 (혈압 → 고혈압, 혈당 → 당뇨)
}

const num = (key: RecordField['key'], label: string, placeholder: string, decimal = false): RecordField => ({
  key,
  label,
  placeholder,
  decimal,
})

// 탭 순서 = Figma M07 (혈압·혈당·체중·걸음·운동·음주·식단). 식단은 현지 님 MealsPage(/records/meals)라 여기 없음
export const RECORD_TYPES: RecordType[] = [
  {
    kind: 'blood-pressure',
    logType: 'BLOOD_PRESSURE',
    tab: '혈압',
    title: '혈압',
    unit: 'mmHg',
    fields: [num('value', '수축기 혈압 (mmHg)', '예: 128'), num('value2', '이완기 혈압 (mmHg)', '예: 82')],
    hint: '집에서 잰 값만 그래프에 보여요. 검진 수치와 섞지 않아요.',
    trendDisease: 'HYPERTENSION',
  },
  {
    kind: 'blood-glucose',
    logType: 'BLOOD_GLUCOSE',
    tab: '혈당',
    title: '혈당',
    unit: 'mg/dL',
    fields: [num('value', '혈당 (mg/dL)', '예: 105')],
    trendDisease: 'DIABETES',
  },
  { kind: 'weight', logType: 'WEIGHT', tab: '체중', title: '체중', unit: 'kg', fields: [num('value', '체중 (kg)', '예: 68.5', true)] },
  {
    kind: 'steps',
    logType: 'STEPS',
    tab: '걸음',
    title: '걸음 수',
    unit: '보',
    fields: [num('value', '걸음 수 (보)', '예: 6000')],
    hint: '하루에 한 번 기록해요. 같은 날 다시 넣으면 그날 값이 바뀌어요.',
  },
  {
    kind: 'exercise',
    logType: 'EXERCISE',
    tab: '운동',
    title: '운동',
    unit: '분',
    fields: [num('value', '운동 시간 (분)', '예: 30')],
  },
  {
    kind: 'alcohol',
    logType: 'ALCOHOL',
    tab: '음주',
    title: '음주',
    unit: '잔',
    fields: [num('value', '마신 잔 수 (잔)', '예: 2', true)],
    hint: '술 종류 상관없이 마신 잔 수로 넣어 주세요 (캔맥주 1개는 1.5잔). 안 마신 날은 0으로 넣어도 돼요.', // 설문 12번(v1.2)과 같은 기준
  },
]

export const DEFAULT_RECORD_KIND = RECORD_TYPES[0].kind
export const MEALS_TAB = { kind: 'meals', tab: '식단', path: '/records/meals' } as const

export function recordTypeOf(kind: string | undefined): RecordType | undefined {
  return RECORD_TYPES.find((type) => type.kind === kind)
}

/** 목록에 보이는 값: 혈압은 "132/84 mmHg", 나머지는 "68.5 kg" */
export function formatLogValue(type: RecordType, value: number, value2: number | null): string {
  const main = value2 === null ? `${value}` : `${value}/${value2}`
  return `${main} ${type.unit}`
}

/** 입력칸 글자 → 서버로 보낼 숫자. 빈칸·숫자가 아니면 null (화면이 "입력해 주세요" 표시) */
export function parseFieldValue(text: string): number | null {
  const trimmed = text.trim()
  if (trimmed === '') return null
  const value = Number(trimmed)
  return Number.isFinite(value) ? value : null
}

// 평소 범위를 크게 벗어난 값 : 저장 전에 한 번 묻고(오타 막기), 그래프에서 그 점만 빨갛게 (4주차 멘토링 8번 "혈당 400이 그래프에 그대로 찍힘")
// [이 값보다 낮으면, 이 값 이상이면]. 혈당 70 미만은 저혈당, 혈압 90/60 미만과 180/120 이상은 검진 구간 기준과 같음 (api.md 4장)
// 혈당 300 이상은 공식 기준이 아니라 "많이 높음"으로 정한 값 (공복, 식후를 몰라서. #349 성은 확인)
const UNUSUAL_RANGE: Partial<Record<DailyLogType, Partial<Record<RecordField['key'], readonly [number, number]>>>> = {
  BLOOD_GLUCOSE: { value: [70, 300] },
  BLOOD_PRESSURE: { value: [90, 180], value2: [60, 120] },
}

/** 평소 범위에서 얼마나 벗어났는지 (안이면 0). 하루에 여러 번 쟀을 때 가장 벗어난 기록을 고를 때 씀 */
export function unusualDistance(logType: DailyLogType, key: RecordField['key'], value: number): number {
  const range = UNUSUAL_RANGE[logType]?.[key]
  if (range === undefined) return 0
  if (value < range[0]) return range[0] - value
  return value >= range[1] ? value - range[1] + 1 : 0
}

export function isUnusualValue(logType: DailyLogType, key: RecordField['key'], value: number): boolean {
  return unusualDistance(logType, key, value) > 0
}

// 서버가 422로 막는 값 (app/services/health_log_rules.py RULES, 문구도 같음). 확인 창을 띄우지 않고 바로 막음
// (12/15 현지 E2E: 70/120, 9999/-5에도 "맞아요, 이 값으로 저장"이 떠서 눌러 봐야 서버 오류가 났음)
const ALLOWED_RANGE: Partial<Record<DailyLogType, Partial<Record<RecordField['key'], readonly [number, number, string]>>>> = {
  BLOOD_GLUCOSE: { value: [40, 600, '혈당은'] },
  BLOOD_PRESSURE: { value: [60, 260, '수축기 혈압은'], value2: [30, 160, '이완기 혈압은'] },
}

/** 저장할 수 없는 값이면 안내 문구, 아니면 null */
export function impossibleValueText(logType: DailyLogType, value: number, value2?: number | null): string | null {
  for (const [key, input] of [['value', value], ['value2', value2]] as const) {
    const range = ALLOWED_RANGE[logType]?.[key]
    if (!range || input == null) continue
    if (input < range[0] || input > range[1]) return `${range[2]} ${range[0]}~${range[1]} 사이로 입력해 주세요.`
    // 혈압, 혈당은 서버가 정수만 받음 (decimal_places 0). 범위 다음, 다음 칸 전에 보는 순서도 서버와 같게 (#425 현지 리뷰)
    if (!Number.isInteger(input)) return `${range[2]} 정수로 입력해 주세요.`
  }
  if (logType === 'BLOOD_PRESSURE' && value2 != null && value <= value2) return '수축기 혈압(높은 값)이 이완기 혈압(낮은 값)보다 커야 해요.'
  return null
}

// 혈당 300 이상, 70 미만은 저장 뒤 재측정, 진료 안내 카드 (#349 성은 리뷰: 오타가 아니면 이미 진료가 필요할 수 있는 값)
export function glucoseAlert(logType: DailyLogType, value: number): 'high' | 'low' | null {
  if (logType !== 'BLOOD_GLUCOSE') return null
  if (value >= 300) return 'high'
  return value < 70 ? 'low' : null
}

// 집에서 잰 혈압이 180 또는 120 이상이면 저장 뒤 응급 안내 카드 (검진 구간 SEVERE와 같은 기준, 서버 checkup_bands.py)
export function isSevereBloodPressure(logType: DailyLogType, value: number, value2?: number): boolean {
  return logType === 'BLOOD_PRESSURE' && (value >= 180 || (value2 ?? 0) >= 120)
}
