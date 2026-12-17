// frontend/src/weekly/weekly.test.ts
// S-11 주간 재설문: 주 계산, 주간 기록 6종(6-4 본문·검사), 재설문 미리 채우기

import { describe, expect, it } from 'vitest'
import type { WeeklyLog } from '../api/healthLogs'
import { SURVEY_DEFINITION_ONBOARDING } from '../survey/definition'
import { weeklyAnswersFromProfile } from '../survey/payload'
import type { SurveyDefinition } from '../survey/types'
import { drinkerSmokerAnswers } from '../survey/testFixtures'
import { mondayOf } from './week'
import {
  buildWeeklyBody,
  formFromWeeklyLog,
  hoursError,
  SLEEP_LABEL,
  validateWeeklyForm,
  WEEKLY_ITEMS,
  type WeeklyForm,
} from './weeklyRecord'

describe('mondayOf (KST 월요일, 6-4·7-3 week_start)', () => {
  it('그 주 월요일, 월요일은 그대로, 일요일은 앞 월요일', () => {
    expect(mondayOf('2026-12-03')).toBe('2026-11-30') // 목
    expect(mondayOf('2026-11-30')).toBe('2026-11-30') // 월
    expect(mondayOf('2026-12-06')).toBe('2026-11-30') // 일
    expect(mondayOf('2026-12-07')).toBe('2026-12-07') // 다음 월
  })

  it('달·해가 바뀌어도 맞음', () => {
    expect(mondayOf('2027-01-03')).toBe('2026-12-28') // 일요일 → 지난해 월요일
    expect(mondayOf('2028-03-01')).toBe('2028-02-28') // 윤년 2월
  })
})

describe('주간 기록 6종 (survey-mapping.md 기록·챌린지용 문항)', () => {
  const empty = formFromWeeklyLog(null)
  const form = (overrides: Partial<WeeklyForm>): WeeklyForm => ({ ...empty, ...overrides })

  it('보기 저장값은 대응표 그대로 (걷기 0~7, 근력 0~5, 아침·스트레스 0~3)', () => {
    const values = Object.fromEntries(
      WEEKLY_ITEMS.flatMap((item) => (item.kind === 'CHOICE' ? [[item.field, item.options.map((o) => o.value)]] : [])),
    )
    expect(values).toEqual({
      walk_days: [0, 1, 2, 3, 4, 5, 6, 7],
      strength_days: [0, 1, 2, 3, 4, 5],
      breakfast: [0, 1, 2, 3],
      stress: [0, 1, 2, 3],
    })
    expect(WEEKLY_ITEMS.map((item) => item.kind)).toEqual(['CHOICE', 'CHOICE', 'HOURS', 'SLEEP', 'CHOICE', 'CHOICE'])
  })

  it('문구는 제9기 조사표 원문 뜻대로 (#217 성은 님 리뷰): 걷기 "한 번에", 앉아 있는 시간 "누워 있는·자는 시간 빼고", 수면 일하는 날·쉬는 날', () => {
    const [walk, , sitting] = WEEKLY_ITEMS
    expect(walk).toMatchObject({
      title: '지난 1주일 동안 한 번에 10분 이상 걸은 날은 며칠인가요?',
      help: '출퇴근, 이동, 운동으로 걸은 것 모두 포함해요',
    })
    expect(sitting.title).toBe('평소 하루에 앉아 있거나 누워 있는 시간은 몇 시간인가요? (자는 시간은 빼고)')
    expect(SLEEP_LABEL).toEqual({ sleep_weekday_hours: '주중(일하는 날)', sleep_weekend_hours: '주말(쉬는 날)' })
  })

  it('6-5 응답으로 미리 채움, 없으면 모두 빈칸', () => {
    const log: WeeklyLog = {
      week_start: '2026-11-30',
      walk_days: 3,
      strength_days: null,
      sitting_hours: 9,
      sleep_weekday_hours: 6.5,
      sleep_weekend_hours: 8,
      breakfast: 2,
      stress: 1,
    }
    expect(formFromWeeklyLog(log)).toEqual({ ...empty, walk_days: 3, sitting_hours: 9, sleep_weekday_hours: 6.5, sleep_weekend_hours: 8, breakfast: 2, stress: 1 })
    expect(Object.values(empty).every((v) => v === null)).toBe(true)
  })

  it('시간 칸: 빈칸 통과, 0~24, 소수 첫째 자리까지 (서버 DTO와 같게)', () => {
    expect(hoursError(null)).toBeNull()
    expect(hoursError(0)).toBeNull()
    expect(hoursError(24)).toBeNull()
    expect(hoursError(6.5)).toBeNull()
    expect(hoursError(24.5)).toBe('0~24시간 사이로 입력해 주세요.')
    expect(hoursError(6.25)).toBe('소수 첫째 자리까지 입력해 주세요.')
    expect(hoursError(Number.NaN)).toBe('숫자를 입력해 주세요.')
  })

  it('수면은 주중·주말 같이 (한쪽만이면 빈 쪽에 안내), 다 비우면 통과', () => {
    expect(validateWeeklyForm(form({ sleep_weekday_hours: 7 }))).toEqual({ sleep_weekend_hours: '주말도 입력해 주세요.' })
    expect(validateWeeklyForm(form({ sleep_weekend_hours: 9 }))).toEqual({ sleep_weekday_hours: '주중도 입력해 주세요.' })
    expect(validateWeeklyForm(form({ sleep_weekday_hours: 7, sleep_weekend_hours: 9 }))).toEqual({})
    expect(validateWeeklyForm(empty)).toEqual({})
  })

  it('6-4 본문: 바뀐 칸만, 비운 칸은 null(삭제), 그대로인 칸은 안 보냄', () => {
    const initial = form({ walk_days: 3, sitting_hours: 9, stress: 1 })
    expect(buildWeeklyBody(initial, initial)).toEqual({}) // 바뀐 게 없으면 요청 안 함
    expect(buildWeeklyBody(initial, { ...initial, walk_days: 5, sitting_hours: null, breakfast: 0 })).toEqual({
      walk_days: 5,
      sitting_hours: null,
      breakfast: 0,
    })
  })

  it('수면은 한쪽만 바뀌어도 주중·주말을 같이 보냄 (한쪽만 오면 서버 400)', () => {
    const initial = form({ sleep_weekday_hours: 6.5, sleep_weekend_hours: 8 })
    expect(buildWeeklyBody(initial, { ...initial, sleep_weekday_hours: 7 })).toEqual({ sleep_weekday_hours: 7, sleep_weekend_hours: 8 })
    expect(buildWeeklyBody(initial, { ...initial, sleep_weekday_hours: null, sleep_weekend_hours: null })).toEqual({
      sleep_weekday_hours: null,
      sleep_weekend_hours: null,
    })
  })
})

describe('주간 재설문 미리 채우기 (3-2 → WEEKLY)', () => {
  // 3-6 WEEKLY 모양: 재설문에서 묻는 문항만 (survey-mapping.md "재설문: 물음"), 13·16번에 ask_when_applicable
  const weeklyDef = (askBinge: boolean, askCigarettes: boolean): SurveyDefinition => ({
    ...SURVEY_DEFINITION_ONBOARDING,
    kind: 'WEEKLY',
    questions: SURVEY_DEFINITION_ONBOARDING.questions
      .filter((q) => [2, 3, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21].includes(q.no))
      .map((q) => (q.no === 13 ? { ...q, ask_when_applicable: askBinge } : q.no === 16 ? { ...q, ask_when_applicable: askCigarettes } : q)),
  })

  it('몸무게·음주·흡연·진단은 채우고, 허리둘레는 비움 (WEEKLY는 복사 안 함)', () => {
    const answers = weeklyAnswersFromProfile(weeklyDef(false, false), drinkerSmokerAnswers(), 'MALE')
    expect(answers).toMatchObject({ weight_kg: 78.2, alcohol_ever: 2, alcohol_frequency: 4, smoking_current: 1, is_diabetes_diagnosed: false })
    expect('waist_cm' in answers).toBe(false)
    expect('height_cm' in answers).toBe(false) // 안 묻는 문항은 정의에 없어서 안 들어감
  })

  it('ask_when_applicable false인 13·16번은 숨겨서 안 채움 (서버가 직전 값 복사)', () => {
    const answers = weeklyAnswersFromProfile(weeklyDef(false, false), drinkerSmokerAnswers(), 'MALE')
    expect('binge_frequency' in answers).toBe(false)
    expect('cigarettes_per_day' in answers).toBe(false)
  })

  it('ask_when_applicable true면 직전이 비해당(8·888)이라 비워 둠', () => {
    const profile = { ...drinkerSmokerAnswers(), binge_frequency: 8, cigarettes_per_day: 888 }
    const answers = weeklyAnswersFromProfile(weeklyDef(true, true), profile, 'MALE')
    expect('binge_frequency' in answers).toBe(false)
    expect('cigarettes_per_day' in answers).toBe(false)
  })

  it('숨겨진 문항의 비해당 코드는 빠져서, 상위 답을 바꾸면 빈칸으로 다시 보임', () => {
    const profile = { ...drinkerSmokerAnswers(), alcohol_frequency: 1, alcohol_amount: 8 } // 빈도 "전혀" → 12번은 서버가 8
    const answers = weeklyAnswersFromProfile(weeklyDef(true, false), profile, 'MALE')
    expect(answers.alcohol_frequency).toBe(1)
    expect('alcohol_amount' in answers).toBe(false)
  })

  it('보이는 문항인데 보기에 없는 값(서버가 채운 8 등)은 안 채움', () => {
    const profile = { ...drinkerSmokerAnswers(), alcohol_amount: 8 } // 빈도 4인데 8이 남은 경우 (방어)
    const answers = weeklyAnswersFromProfile(weeklyDef(false, false), profile, 'MALE')
    expect('alcohol_amount' in answers).toBe(false)
    expect(answers.alcohol_frequency).toBe(4)
  })
})
