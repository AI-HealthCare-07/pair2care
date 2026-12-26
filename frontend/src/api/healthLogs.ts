// frontend/src/api/healthLogs.ts
// 6장 건강 기록 (api.md 6-0~6-3, 6-4·6-5 주간 기록)
//  - 홈(S-12) 컨디션: 좋음 2 · 보통 1 · 나쁨 0, 같은 날(KST) 다시 저장하면 서버가 덮어씀
//  - 기록 탭(S-19): 일일 기록 6종 조회·저장 (값 범위·소수점은 서버가 검사하고 400 문구를 줌)

import { ApiError, apiFetch, toApiError } from './client'
import { readCrisisNotice, type CrisisNotice } from './crisisNotice'
import { dateInSeoul } from './challenges'

export type ConditionValue = 0 | 1 | 2

const useMock = import.meta.env.VITE_USE_MOCK === 'true'
let mockCondition: ConditionValue | null = null

function toCondition(value: unknown): ConditionValue | null {
  return value === 0 || value === 1 || value === 2 ? value : null
}

/** 6-2로 오늘(KST) 컨디션 읽기. 기록이 없으면 null */
export async function getTodayCondition(signal?: AbortSignal): Promise<ConditionValue | null> {
  if (useMock) return mockCondition
  const today = dateInSeoul()
  const query = new URLSearchParams({ log_type: 'CONDITION', from: today, to: today })
  const res = await apiFetch(`/health-logs?${query}`, { signal, cache: 'no-store' })
  if (!res.ok) throw await toApiError(res)
  const body = (await res.json()) as { items: { value: unknown }[] }
  return toCondition(body.items.at(-1)?.value) // 하루 1행이지만 혹시 여러 개면 마지막
}

/** 6-1 저장 (200 덮어씀 · 201 새로 둘 다 성공). measured_at은 생략 → 서버가 지금 시각 */
export async function saveCondition(value: ConditionValue): Promise<void> {
  if (useMock) {
    mockCondition = value
    return
  }
  const res = await apiFetch('/health-logs', { method: 'POST', body: JSON.stringify({ log_type: 'CONDITION', value }) })
  if (!res.ok) throw await toApiError(res)
}

/** 기록 탭에서 쓰는 일일 기록 종류 (api.md 6-0 위쪽, 컨디션 제외) */
export type DailyLogType = 'BLOOD_PRESSURE' | 'BLOOD_GLUCOSE' | 'WEIGHT' | 'STEPS' | 'EXERCISE' | 'ALCOHOL'

/** 6-2 응답 한 행 */
export interface HealthLog {
  id: number
  log_type: DailyLogType
  value: number
  value2: number | null // 혈압 이완기만
  unit: string | null
  measured_at: string // ISO, +09:00
  memo: string | null
}

export interface NewHealthLog {
  log_type: DailyLogType
  value: number
  value2?: number
  measured_at: string // "2026-11-19T07:40" (시간대 없으면 서버가 KST로 봄)
  memo?: string // 선택, 500자까지. 위기 표현이 있으면 응답에 crisis_notice (REQ-NFR-015)
}

// 가짜 모드: 저장한 값을 메모리에만 둠 (새로고침하면 사라짐)
const mockLogs: HealthLog[] = []

/** 6-2: 기간(KST 날짜, 양끝 포함) 안의 기록, measured_at 오름차순 */
export async function listHealthLogs(logType: DailyLogType, from: string, to: string, signal?: AbortSignal): Promise<HealthLog[]> {
  if (useMock) return mockLogs.filter((log) => log.log_type === logType)
  const query = new URLSearchParams({ log_type: logType, from, to })
  const res = await apiFetch(`/health-logs?${query}`, { signal, cache: 'no-store' })
  if (!res.ok) throw await toApiError(res)
  return ((await res.json()) as { items: HealthLog[] }).items
}

// 가짜 모드에서 109 안내를 볼 수 있게 서버 키워드 몇 개만 (진짜 검사는 서버 crisis_notice.py)
const DEMO_CRISIS_WORDS = ['자살', '자해', '죽고싶']
const DEMO_CRISIS_NOTICE: CrisisNotice = {
  title: '혹시 마음이 힘드신가요?',
  message: '혹시 힘든 마음이 있다면 자살예방 상담전화 109에 전화해 보세요. 24시간 이야기를 들어 드려요.',
  phone: '109',
}

const mockNotice = (memo: string | null | undefined): CrisisNotice | null => {
  const compact = (memo ?? '').replace(/\s/g, '')
  return DEMO_CRISIS_WORDS.some((word) => compact.includes(word)) ? DEMO_CRISIS_NOTICE : null
}

/**
 * 6-1 저장. 걸음 수는 같은 날이면 서버가 덮어씀(200). 범위 밖 등은 ApiError(400, 서버 문구).
 * 메모에 위기 표현이 있으면 109 안내를 돌려줌, 없으면 null (REQ-NFR-015, #259)
 */
export async function createHealthLog(body: NewHealthLog): Promise<CrisisNotice | null> {
  if (useMock) {
    mockLogs.push({ id: Math.max(0, ...mockLogs.map((log) => log.id)) + 1, value2: null, unit: null, memo: null, ...body, measured_at: `${body.measured_at}:00+09:00` })
    return mockNotice(body.memo)
  }
  const res = await apiFetch('/health-logs', { method: 'POST', body: JSON.stringify(body) })
  if (!res.ok) throw await toApiError(res)
  return readCrisisNotice(await res.json().catch(() => null))
}

/** 6-3 수정에 보내는 값. 보낸 필드만 바뀌고, 메모는 null이면 지워짐 */
export type HealthLogChanges = Partial<Pick<HealthLog, 'value' | 'measured_at' | 'memo'>> & { value2?: number }

const isMine = (id: number) => (log: HealthLog) => log.id === id

/** 6-3 수정. 안내(crisis_notice)는 6-1과 같음. 이미 지운 기록이면 ApiError 404 */
export async function updateHealthLog(id: number, changes: HealthLogChanges): Promise<CrisisNotice | null> {
  if (useMock) {
    const log = mockLogs.find(isMine(id))
    if (!log) throw new ApiError(404, '기록을 찾을 수 없어요.')
    Object.assign(log, changes, changes.measured_at ? { measured_at: `${changes.measured_at}:00+09:00` } : {})
    return mockNotice(log.memo)
  }
  const res = await apiFetch(`/health-logs/${id}`, { method: 'PATCH', body: JSON.stringify(changes) })
  if (!res.ok) throw await toApiError(res)
  return readCrisisNotice(await res.json().catch(() => null))
}

/** 6-3 삭제. 404는 다른 기기에서 이미 지운 것이라 성공으로 봄 */
export async function deleteHealthLog(id: number): Promise<void> {
  if (useMock) {
    const index = mockLogs.findIndex(isMine(id))
    if (index >= 0) mockLogs.splice(index, 1)
    return
  }
  const res = await apiFetch(`/health-logs/${id}`, { method: 'DELETE' })
  if (!res.ok && res.status !== 404) throw await toApiError(res)
}

// ─────────────────────────────────────────────
// 6-4·6-5 주간 기록 6종 (S-11 뒷부분). 그 주 월요일 1행, 모두 선택
// ─────────────────────────────────────────────

/** 6-5 응답 = 6-4 응답. 없는 항목은 null */
export interface WeeklyLog {
  week_start: string // 그 주 월요일 "2026-11-30"
  walk_days: number | null // 0~7
  strength_days: number | null // 0~5 (5 = 5일 이상)
  sitting_hours: number | null // 0~24, 소수 첫째 자리
  sleep_weekday_hours: number | null
  sleep_weekend_hours: number | null
  breakfast: number | null // 0 거의 안 함 ~ 3 주 5~7회
  stress: number | null // 0 거의 안 느낌 ~ 3 대단히 많이
}

export type WeeklyLogField = Exclude<keyof WeeklyLog, 'week_start'>

/** 6-4 요청: 보낸 항목만 저장·덮어씀, null이면 그 항목 삭제, 안 보낸 항목은 그대로. 수면은 주중·주말을 같이 */
export type WeeklyLogBody = Partial<Record<WeeklyLogField, number | null>>

const EMPTY_WEEKLY: Omit<WeeklyLog, 'week_start'> = {
  walk_days: null,
  strength_days: null,
  sitting_hours: null,
  sleep_weekday_hours: null,
  sleep_weekend_hours: null,
  breakfast: null,
  stress: null,
}
const mockWeekly = new Map<string, WeeklyLog>()

/** 6-5. 그 주 기록이 없어도 200 (항목이 전부 null) */
export async function getWeeklyLog(weekStart: string, signal?: AbortSignal): Promise<WeeklyLog> {
  if (useMock) return mockWeekly.get(weekStart) ?? { week_start: weekStart, ...EMPTY_WEEKLY }
  const res = await apiFetch(`/health-logs/weekly/${weekStart}`, { signal, cache: 'no-store' })
  if (!res.ok) throw await toApiError(res)
  return (await res.json()) as WeeklyLog
}

/** 6-4. 응답은 저장 뒤 그 주 전체 (6-5와 같은 모양) */
export async function saveWeeklyLog(weekStart: string, body: WeeklyLogBody): Promise<WeeklyLog> {
  if (useMock) {
    const saved = { ...(mockWeekly.get(weekStart) ?? { week_start: weekStart, ...EMPTY_WEEKLY }), ...body }
    mockWeekly.set(weekStart, saved)
    return saved
  }
  const res = await apiFetch(`/health-logs/weekly/${weekStart}`, { method: 'PUT', body: JSON.stringify(body) })
  if (!res.ok) throw await toApiError(res)
  return (await res.json()) as WeeklyLog
}
