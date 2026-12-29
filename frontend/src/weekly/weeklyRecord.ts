// frontend/src/weekly/weeklyRecord.ts
// S-11 뒷부분 주간 기록 6종 (Figma M02-b, api.md 6-4·6-5, survey-mapping.md "기록·챌린지용 문항").
// 예측에는 안 쓰고 기록·추천용. 모두 선택이라 빈칸이어도 저장 가능.
// 문항 문구는 국건영 조사표(BE3_31·BE5_1·BE8_1·BP16·L_BR_FQ·BP1)를 짧게 줄인 것.
// 제9기 조사표(2022 면접·2024 자기기입) 원문 대조: 걷기·앉아 있는 시간·수면 라벨은 원문 뜻대로 고침 (#217 성은 님 리뷰)

import type { WeeklyLog, WeeklyLogBody, WeeklyLogField } from '../api/healthLogs'

export interface WeeklyChoiceItem {
  kind: 'CHOICE'
  field: 'walk_days' | 'strength_days' | 'breakfast' | 'stress'
  title: string
  help?: string // 제목 아래 작은 안내 한 줄
  options: { label: string; value: number }[]
}

export interface WeeklyHoursItem {
  kind: 'HOURS'
  field: 'sitting_hours'
  title: string
  help?: string
}

export interface WeeklySleepItem {
  kind: 'SLEEP' // 주중·주말 두 칸이 한 항목 (서버도 한 행, 같이 와야 저장)
  title: string
}

export type WeeklyItem = WeeklyChoiceItem | WeeklyHoursItem | WeeklySleepItem

const days = (last: string) => [
  { label: '전혀 하지 않음', value: 0 },
  ...[1, 2, 3, 4, 5, 6].map((n) => ({ label: `${n}일`, value: n })),
  { label: last, value: 7 },
]

/** 화면 순서 = 배열 순서. 보기 문구·저장값은 survey-mapping.md 표 그대로 */
export const WEEKLY_ITEMS: WeeklyItem[] = [
  {
    // BE3_31 "한번에 적어도 10분 이상 걸은 날" — 하루 합계 10분으로 읽히지 않게 "한 번에"
    kind: 'CHOICE',
    field: 'walk_days',
    title: '지난 1주일 동안 한 번에 10분 이상 걸은 날은 며칠인가요?',
    help: '출퇴근, 이동, 운동으로 걸은 것 모두 포함해요',
    options: days('7일(매일)'),
  },
  {
    kind: 'CHOICE',
    field: 'strength_days',
    title: '지난 1주일 동안 근력운동(팔굽혀펴기, 아령 등)을 한 날은 며칠인가요?',
    options: [
      { label: '전혀 하지 않음', value: 0 },
      ...[1, 2, 3, 4].map((n) => ({ label: `${n}일`, value: n })),
      { label: '5일 이상', value: 5 },
    ],
  },
  // BE8_1 "자는 시간을 제외하고, 평소 하루에 앉아 있거나 누워 있는 시간"
  { kind: 'HOURS', field: 'sitting_hours', title: '평소 하루에 앉아 있거나 누워 있는 시간은 몇 시간인가요? (자는 시간은 빼고)' },
  { kind: 'SLEEP', title: '평소 하루에 몇 시간 자나요?' },
  {
    kind: 'CHOICE',
    field: 'breakfast',
    title: '지난 1주일 동안 아침을 얼마나 먹었나요?',
    options: [
      { label: '거의 안 함', value: 0 },
      { label: '주 1~2회', value: 1 },
      { label: '주 3~4회', value: 2 },
      { label: '주 5~7회', value: 3 },
    ],
  },
  {
    kind: 'CHOICE',
    field: 'stress',
    title: '평소 스트레스를 얼마나 느끼나요?',
    options: [
      { label: '거의 안 느낌', value: 0 },
      { label: '조금', value: 1 },
      { label: '많이', value: 2 },
      { label: '대단히 많이', value: 3 },
    ],
  },
]

/** 화면에서 모은 값. 고르지 않은 칸은 null */
export type WeeklyForm = Record<WeeklyLogField, number | null>

export const HOURS_FIELDS = ['sitting_hours', 'sleep_weekday_hours', 'sleep_weekend_hours'] as const
const SLEEP_FIELDS = ['sleep_weekday_hours', 'sleep_weekend_hours'] as const
const ALL_FIELDS: WeeklyLogField[] = [
  'walk_days',
  'strength_days',
  'sitting_hours',
  'sleep_weekday_hours',
  'sleep_weekend_hours',
  'breakfast',
  'stress',
]

/** 수면 두 칸 이름. BP16 "주중(또는 일하는 날)" / "주말(또는 일하지 않는 날)" → 교대근무도 헷갈리지 않게 */
export const SLEEP_LABEL = { sleep_weekday_hours: '주중(일하는 날)', sleep_weekend_hours: '주말(쉬는 날)' } as const

/** 수면 한쪽만 채웠을 때 빈 쪽 칸 아래 안내 (두 칸이 좁아서 짧게) */
export const SLEEP_PAIR_MESSAGE = { sleep_weekday_hours: '주중도 입력해 주세요.', sleep_weekend_hours: '주말도 입력해 주세요.' } as const

/** 6-5 응답 → 화면 값 (이번 주에 이미 저장한 기록을 미리 채움) */
export function formFromWeeklyLog(log: WeeklyLog | null): WeeklyForm {
  const form = {} as WeeklyForm
  for (const field of ALL_FIELDS) form[field] = log?.[field] ?? null
  return form
}

/** 시간 칸 한 개 검사 (서버 DTO: 0~24, 소수 첫째 자리). 빈칸은 선택이라 통과 */
export function hoursError(value: number | null): string | null {
  if (value === null) return null
  if (!Number.isFinite(value)) return '숫자를 입력해 주세요.'
  if (value < 0 || value > 24) return '0~24시간 사이로 입력해 주세요.'
  if (Math.round(value * 10) !== value * 10) return '소수 첫째 자리까지 입력해 주세요.'
  return null
}

/** 저장 전 전체 검사. 칸 이름 → 문구 (빈 객체면 저장 가능) */
export function validateWeeklyForm(form: WeeklyForm): Partial<Record<WeeklyLogField, string>> {
  const errors: Partial<Record<WeeklyLogField, string>> = {}
  for (const field of HOURS_FIELDS) {
    const message = hoursError(form[field])
    if (message) errors[field] = message
  }
  // 수면은 한 행이라 한쪽만 있으면 서버가 400 → 빈 쪽에 안내
  const [weekday, weekend] = SLEEP_FIELDS.map((f) => form[f])
  if (weekday !== null && weekend === null) errors.sleep_weekend_hours ??= SLEEP_PAIR_MESSAGE.sleep_weekend_hours
  if (weekday === null && weekend !== null) errors.sleep_weekday_hours ??= SLEEP_PAIR_MESSAGE.sleep_weekday_hours
  return errors
}

/**
 * 6-4 요청 본문. 처음 불러온 값(initial)과 비교해 바뀐 칸만 보냄
 *  - 새로 채우거나 고친 칸 → 값
 *  - 원래 있었는데 비운 칸 → null (서버가 그 항목을 지움)
 *  - 그대로인 칸 → 안 보냄 (안 보낸 항목은 서버가 그대로 둠)
 *  - 수면은 한쪽만 바뀌어도 주중·주말을 같이 보냄 (한쪽만 오면 400)
 * 보낼 게 없으면 빈 객체 → 화면은 저장 요청 없이 넘어감
 */
export function buildWeeklyBody(initial: WeeklyForm, form: WeeklyForm): WeeklyLogBody {
  const body: WeeklyLogBody = {}
  for (const field of ALL_FIELDS) {
    if ((SLEEP_FIELDS as readonly string[]).includes(field)) continue
    if (form[field] !== initial[field]) body[field] = form[field]
  }
  if (SLEEP_FIELDS.some((f) => form[f] !== initial[f])) {
    for (const f of SLEEP_FIELDS) body[f] = form[f]
  }
  return body
}
