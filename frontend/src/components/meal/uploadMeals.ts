// frontend/src/components/meal/uploadMeals.ts
// 식단 사진 여러 장을 한 장씩 차례로 올림 (api.md 10-1 "여러 장 올리기"). 사진마다 식단 기록 1개
//  - 동시에 보내지 않음 : 서버가 기다리는 요청을 5개까지만 받아서 다른 사용자까지 503이 날 수 있음

import { getAuthGeneration } from '../../api/client'
import { MealApiError } from '../../api/meals'
import { mealsApi } from '../../api/mealsApi'
import { currentSlot, slotUpload, type Slot } from './mealSlots'

interface Options {
  /** "+ 기록" 칸으로 올리면 그 날짜와 끼니, "식단 사진 올리기"면 null (시작할 때의 끼니) */
  target: { date: string; slot: Slot } | null
  /** 다음 사진을 올리기 전에 물어봄. 화면을 떠났으면 true */
  shouldStop: () => boolean
  /** 지금 올리는 사진이 몇 번째인지 (1부터) */
  onProgress: (photo: number) => void
  now?: () => Date
}

export interface UploadResult {
  total: number
  /** 기록이 생긴 식단 번호, 고른 순서 */
  mealIds: number[]
  /** mealIds 중 분석을 시작하지 못한 수 */
  notStarted: number
  /** 올리지 못한 사진 (photo는 1부터) */
  failures: { photo: number; status: number; message: string }[]
  /**
   * 끝까지 가지 못했으면 멈춘 이유와 사진. 다 돌았으면 null
   *  - UNSURE : 그 사진이 저장됐는지 모름, ERROR : 나머지도 안 되는 오류(failures에 있음), LEFT : 그 사진부터 안 올림
   */
  stop: { reason: 'UNSURE' | 'ERROR' | 'LEFT'; photo: number } | null
}

/** 한 장을 보내는 시간보다 넉넉한 값. 401이면 보내기 30초, 토큰 갱신 10초, 다시 보내기 30초까지 걸림 (api/client.ts) */
const SEND_MARGIN_MS = 120_000

/**
 * 누른 끼니로 저장되게 보낼 먹은 시각. 안 보내면 서버가 사진을 다 받은 시각으로 저장하므로,
 * 보내는 사이 끼니가 넘어갈 것 같으면 대표 시각을 보냄 (api.md 10-1)
 */
export function eatenAtToSend(date: string, slot: Slot, now: Date): string | undefined {
  return slotUpload(date, slot, new Date(now.getTime() + SEND_MARGIN_MS)).eatenAt
}

/** 서버가 저장하지 않았다고 확실히 알 수 있는 오류. 500대와 409는 저장됐을 수도 있음 (api.md 10-1) */
const isNotSaved = (status: number) => status === 503 || (status < 500 && status !== 409)

export async function uploadMeals(files: File[], { target, shouldStop, onProgress, now = () => new Date() }: Options): Promise<UploadResult> {
  const result: UploadResult = { total: files.length, mealIds: [], notStarted: 0, failures: [], stop: null }
  const generation = getAuthGeneration()
  const { date, slot } = target ?? currentSlot(now()) // 올리는 사이 끼니나 날짜가 넘어가도 한 끼니로

  for (const [index, file] of files.entries()) {
    const photo = index + 1
    // 로그인이 바뀌었으면 남은 사진이 다른 계정에 저장되지 않게 멈춤
    if (shouldStop() || getAuthGeneration() !== generation) return { ...result, stop: { reason: 'LEFT', photo } }
    onProgress(photo)
    try {
      const { meal_id } = await mealsApi.uploadMeal(file, eatenAtToSend(date, slot, now()))
      result.mealIds.push(meal_id)
    } catch (err) {
      if (err instanceof MealApiError && err.savedMealId !== undefined) {
        result.mealIds.push(err.savedMealId)
        result.notStarted += 1
        continue
      }
      // 시간 초과, 네트워크 끊김은 MealApiError가 아님
      if (!(err instanceof MealApiError) || !isNotSaved(err.status)) return { ...result, stop: { reason: 'UNSURE', photo } }
      result.failures.push({ photo, status: err.status, message: err.message })
      if (err.status === 401 || err.status === 404) return { ...result, stop: { reason: 'ERROR', photo } }
    }
  }
  return result
}

/** 다 올린 뒤 보여 줄 안내. 모두 잘 됐으면 null */
export function uploadNotice({ total, notStarted, failures, stop }: UploadResult): string | null {
  const untried = stop ? total - stop.photo : 0
  const lines: string[] = []
  if (failures.length > 0) {
    const photosByReason = new Map<string, number[]>()
    for (const { photo, message } of failures) photosByReason.set(message, [...(photosByReason.get(message) ?? []), photo])
    // 오류로 멈췄으면 남은 사진도 마지막 실패와 같은 이유로 못 올린 것
    if (stop?.reason === 'ERROR') {
      const photos = photosByReason.get(failures[failures.length - 1].message)
      for (let photo = stop.photo + 1; photo <= total; photo++) photos?.push(photo)
    }
    const reasons = [...photosByReason].map(([message, photos]) => `${photos.join(', ')}번째를 올리지 못했어요. ${message}`)
    lines.push(`사진 ${total}장 중 ${reasons.join(' ')}`)
  }
  if (notStarted > 0) lines.push(`${notStarted}장은 올렸지만 분석을 시작하지 못했어요. 다시 분석하거나 직접 골라 주세요.`)
  if (stop?.reason === 'UNSURE') {
    lines.push(`${stop.photo}번째 사진이 올라갔는지 확인하지 못했어요. 잠시 뒤 목록을 확인해 주세요.`)
    if (untried > 0) lines.push(`남은 ${untried}장은 올리지 않았어요.`)
  }
  return lines.length > 0 ? lines.join(' ') : null
}

/** 식단 API가 아직 없어서(404) 한 장도 못 올렸는지. 앞 사진이 올라갔으면 준비 중 안내로 덮지 않고 목록과 안내를 보여 줌 */
export function isUploadMissing({ mealIds, failures }: UploadResult): boolean {
  return mealIds.length === 0 && failures.some((failure) => failure.status === 404)
}

/**
 * 다 올린 뒤 열 화면. openId가 null이면 목록에 머물며 uploadNotice를 보여 줌
 * 중간에 멈췄으면 목록에서 무엇이 올라갔는지 확인하게 함
 */
export function afterUpload(result: UploadResult): { openId: null } | { openId: number; state: { queue: number[]; uploadNotice: string | null } } {
  const { mealIds, stop } = result
  if (stop || mealIds.length === 0) return { openId: null }
  return { openId: mealIds[0], state: { queue: mealIds, uploadNotice: uploadNotice(result) } }
}
