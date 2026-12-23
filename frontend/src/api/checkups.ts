// frontend/src/api/checkups.ts
// 4장 검진 수치 (api.md 4-1). S-07 저장, 마이 "내 건강 정보"의 최근 검진(4-2 첫 행). 수정, 삭제(4-4, 4-5)는 마이 수정 화면 만들 때

import { apiFetch, toApiError } from './client'
import type { CheckupKey, CheckupValues } from '../checkup/checkupFields'

const useMock = import.meta.env.VITE_USE_MOCK === 'true'

export interface SavedCheckup {
  predictionError: boolean // true면 검진은 저장됐고 예측만 실패 (4-1)
}

/** 4-1 저장 → 서버가 예측을 다시 계산. 400은 ApiError(서버 문구) */
export async function createCheckup(checkedOn: string, values: CheckupValues, source: 'MANUAL' | 'OCR' = 'MANUAL'): Promise<SavedCheckup> {
  if (useMock) {
    const saved: CheckupRecord = { ...EMPTY_VALUES, ...values, id: mockCheckups.length + 1, checked_on: checkedOn }
    mockCheckups = [saved, ...mockCheckups].sort((a, b) => b.checked_on.localeCompare(a.checked_on)) // 같은 날이면 나중에 넣은 것 먼저
    return { predictionError: false }
  }
  const res = await apiFetch('/checkup-records', {
    method: 'POST',
    // source OCR : 결과지 사진(4-6)으로 채운 값을 사용자가 확인해 저장
    body: JSON.stringify({ checked_on: checkedOn, ...values, source }),
  })
  if (!res.ok) throw await toApiError(res)
  const body = (await res.json()) as { prediction_error?: boolean }
  return { predictionError: body.prediction_error === true }
}

/** 4-2 목록의 한 행 (안 넣은 칸은 null) */
export type CheckupRecord = { id: number; checked_on: string } & Record<CheckupKey, number | null>

/** 4-2 최근 검진 목록 (날짜 최신순, 같은 날이면 나중에 넣은 것 먼저) */
export async function listCheckups(limit: number): Promise<CheckupRecord[]> {
  if (useMock) return mockCheckups.slice(0, limit)
  const res = await apiFetch(`/checkup-records?limit=${limit}`)
  if (!res.ok) throw await toApiError(res)
  return ((await res.json()) as { items: CheckupRecord[] }).items
}

/** 4-2 가장 최근 검진 한 건 (날짜 최신순 첫 행). 없으면 null */
export async function getLatestCheckup(): Promise<CheckupRecord | null> {
  return (await listCheckups(1))[0] ?? null
}

// 가짜 모드 : api.md 4-1 예시 값 (중성지방, HDL은 안 넣은 경우)
const MOCK_LATEST_CHECKUP: CheckupRecord = {
  id: 1,
  checked_on: '2026-05-10',
  systolic_bp: 134,
  diastolic_bp: 86,
  fasting_glucose: 108,
  waist_cm: 91,
  triglyceride: null,
  hdl_cholesterol: null,
  hba1c: 5.8,
}

// 가짜 모드 : 지난 검진 (S-09 지난 검진과 비교). 당화혈색소는 안 넣은 경우
const MOCK_PREVIOUS_CHECKUP: CheckupRecord = {
  ...MOCK_LATEST_CHECKUP,
  id: 0,
  checked_on: '2025-05-12',
  systolic_bp: 138,
  diastolic_bp: 88,
  fasting_glucose: 112,
  waist_cm: 92.5,
  hba1c: null,
}

const EMPTY_VALUES: Record<CheckupKey, null> = {
  systolic_bp: null,
  diastolic_bp: null,
  fasting_glucose: null,
  waist_cm: null,
  triglyceride: null,
  hdl_cholesterol: null,
  hba1c: null,
}

let mockCheckups = [MOCK_LATEST_CHECKUP, MOCK_PREVIOUS_CHECKUP] // 새로고침하면 처음 값으로
