// frontend/src/components/meal/MealDayNav.tsx
// S-21 식단 카드 맨 위 날짜 이동 줄: ‹ 12월 22일 (화) › (REQ-FOOD-001)

import { useRef } from 'react'
import { dayLabel, shiftDay } from './mealDays'

type Props = {
  /** 날짜 제목(h2)의 id. 카드가 aria-labelledby로 씀 */
  id: string
  day: string
  today: string
  /** 사진을 올리는 중이면 막음 (날짜를 옮기면 실패 안내를 놓침) */
  disabled: boolean
  onChange: (day: string) => void
  /** 켜 둔 사이 자정이 지났을 수 있어 오늘 날짜는 부르는 쪽에서 다시 셈 */
  onToday: () => void
}

export default function MealDayNav({ id, day, today, disabled, onChange, onToday }: Props) {
  const isToday = day === today
  const titleRef = useRef<HTMLHeadingElement>(null)
  // 오늘에 닿으면 누른 버튼이 사라지거나 막혀 키보드 위치를 잃음 → 날짜 제목으로 옮김
  const focusTitle = () => titleRef.current?.focus({ preventScroll: true })
  return (
    <div className="meal-day">
      <button type="button" className="meal-day__arrow" aria-label="이전 날" disabled={disabled} onClick={() => onChange(shiftDay(day, -1))}>
        <span aria-hidden="true">‹</span>
      </button>
      <div className="meal-day__center">
        <h2 id={id} ref={titleRef} tabIndex={-1} className="meal-card__title" aria-live="polite">
          {isToday && '오늘 '}
          {dayLabel(day)}
        </h2>
        {!isToday && (
          <button type="button" className="meal-day__today" disabled={disabled} onClick={() => {
              focusTitle()
              onToday()
            }}>
            오늘 보기
          </button>
        )}
      </div>
      <button
        type="button"
        className="meal-day__arrow"
        aria-label="다음 날"
        disabled={disabled || isToday}
        onClick={() => {
          const next = shiftDay(day, 1)
          if (next === today) focusTitle()
          onChange(next)
        }}
      >
        <span aria-hidden="true">›</span>
      </button>
    </div>
  )
}
