// 마이 "챌린지 리마인더" 시각 고르기 목록

// 30분 간격 (서버는 10분 단위면 받음). 06:00 ~ 23:30
export const REMINDER_TIMES = Array.from({ length: 36 }, (_, i) => {
  const minutes = 6 * 60 + i * 30
  return `${String(Math.floor(minutes / 60)).padStart(2, '0')}:${minutes % 60 === 0 ? '00' : '30'}`
})

/** 저장된 시각이 30분 목록에 없으면(19:10 같은 10분 단위) 그 값도 넣어 정렬. 안 넣으면 고른 칸이 "시각"으로 보임 */
export function reminderTimeOptions(saved: string | null): string[] {
  return saved && !REMINDER_TIMES.includes(saved) ? [...REMINDER_TIMES, saved].sort() : REMINDER_TIMES
}
