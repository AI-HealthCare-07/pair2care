// 마이 알림 카드 안 "챌린지 리마인더" (api.md 12-2, 12-3). 알림을 켠 기기에서만 보임
// 정한 시각에 오늘 아직 체크 안 한 챌린지가 있으면 알림이 옴. 요일 없이 매일 (12/18 결정)

import { useEffect, useRef, useState } from 'react'
import Checkbox from '../components/common/Checkbox'
import Select from '../components/common/Select'
import {
  getNotificationSettings,
  saveNotificationSetting,
  type NotificationSettingItem,
  type NotificationSettings,
} from '../api/notificationSettings'
import { reminderTimeOptions } from './reminderTimes'

function reminderOf(data: NotificationSettings): NotificationSettingItem | undefined {
  return data.settings.find((item) => item.noti_type === 'CHALLENGE_REMINDER')
}

export default function ReminderSetting() {
  const [reminder, setReminder] = useState<NotificationSettingItem | null>(null)
  const [isSaving, setIsSaving] = useState(false)
  const [message, setMessage] = useState('')
  const savingRef = useRef(false) // 저장이 겹치면 늦게 온 응답이 화면을 되돌림 (#531 코드래빗). 상태보다 먼저 바뀌게 ref로

  useEffect(() => {
    let alive = true
    getNotificationSettings()
      .then((data) => {
        if (alive) setReminder(reminderOf(data) ?? null)
      })
      .catch(() => {
        if (alive) setMessage('리마인더 설정을 불러오지 못했어요.')
      })
    return () => {
      alive = false
    }
  }, [])

  async function save(change: Partial<NotificationSettingItem>) {
    if (savingRef.current) return
    savingRef.current = true
    setIsSaving(true)
    setMessage('')
    try {
      const data = await saveNotificationSetting({ noti_type: 'CHALLENGE_REMINDER', ...change })
      const saved = reminderOf(data) ?? null
      setReminder(saved)
      setMessage(data.warnings?.[0] ?? (saved?.is_enabled ? `✓ 매일 ${saved.notify_at}에 알려 드려요.` : '✓ 리마인더를 껐어요.'))
    } catch {
      setMessage('저장하지 못했어요. 다시 시도해 주세요.')
    } finally {
      savingRef.current = false
      setIsSaving(false)
    }
  }

  if (!reminder) return <p className="home-muted home-live" role="status">{message}</p>
  return (
    <>
      <Checkbox checked={reminder.is_enabled} disabled={isSaving} onChange={() => void save({ is_enabled: !reminder.is_enabled })}>
        챌린지 리마인더
      </Checkbox>
      <p className="home-muted">정한 시각에 오늘 아직 체크하지 않은 챌린지가 있으면 알려 드려요.</p>
      {reminder.is_enabled && (
        <Select
          aria-label="리마인더 시각"
          placeholder="시각"
          options={reminderTimeOptions(reminder.notify_at).map((value) => ({ value, label: value }))}
          value={reminder.notify_at ?? ''}
          onChange={(value) => void save({ notify_at: value })}
        />
      )}
      <p className="home-muted home-live" role="status">
        {message}
      </p>
    </>
  )
}
