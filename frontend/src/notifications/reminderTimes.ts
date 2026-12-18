// 마이 "챌린지 리마인더" 시각 고르기 목록

// 30분 간격 (서버는 10분 단위면 받음). 06:00 ~ 23:30
export const REMINDER_TIMES = Array.from({ length: 36 }, (_, i) => {
  const minutes = 6 * 60 + i * 30
  return `${String(Math.floor(minutes / 60)).padStart(2, '0')}:${minutes % 60 === 0 ? '00' : '30'}`
})
