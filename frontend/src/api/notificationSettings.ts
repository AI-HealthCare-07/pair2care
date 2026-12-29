// frontend/src/api/notificationSettings.ts
// 12-2 알림 설정. 지금 화면은 챌린지 리마인더(요일 없이 시각 하나, 12/18 결정)만 씀

import { apiFetch, toApiError } from './client'

export type NotificationType =
  | 'CHALLENGE_REMINDER'
  | 'PARTNER_ACTIVITY'
  | 'STREAK_ACHIEVED'
  | 'WEEKLY_REPORT'
  | 'CUSTOM_REMINDER'

export interface NotificationSettingItem {
  noti_type: NotificationType
  is_enabled: boolean
  notify_at: string | null // 'HH:MM'
}

export interface NotificationSettings {
  settings: NotificationSettingItem[]
  quiet_start: string | null
  quiet_end: string | null
  warnings?: string[] // PUT 응답에만
}

export async function getNotificationSettings(): Promise<NotificationSettings> {
  const res = await apiFetch('/notification-settings')
  if (!res.ok) throw await toApiError(res)
  return (await res.json()) as NotificationSettings
}

/** 보낸 종류만 바꿈 */
export async function saveNotificationSetting(
  item: Pick<NotificationSettingItem, 'noti_type'> & Partial<NotificationSettingItem>,
): Promise<NotificationSettings> {
  const res = await apiFetch('/notification-settings', { method: 'PUT', body: JSON.stringify({ settings: [item] }) })
  if (!res.ok) throw await toApiError(res)
  return (await res.json()) as NotificationSettings
}
