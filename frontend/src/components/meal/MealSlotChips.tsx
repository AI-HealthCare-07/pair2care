// frontend/src/components/meal/MealSlotChips.tsx
// 음식 고르기(S-22)에서 끼니 고르기. 저녁에 올린 점심 사진처럼 끼니가 잘못 붙은 기록을 고침

import Chip from '../common/Chip'
import { SLOTS, slotChange, type Slot } from './mealSlots'

interface Props {
  value: Slot
  /** 저장된 먹은 시각. 이 날짜가 오늘이면 아직 안 온 끼니는 못 고름 */
  eatenAt: string
  now: Date
  disabled: boolean
  onChange: (slot: Slot) => void
}

export default function MealSlotChips({ value, eatenAt, now, disabled, onChange }: Props) {
  const isBlocked = (slot: Slot) => slotChange(eatenAt, slot, now).blocked !== undefined
  return (
    <>
      <h2 className="meal-section">어느 끼니에 드셨어요?</h2>
      {SLOTS.some(isBlocked) && <p className="meal-section__desc">아직 안 된 끼니는 고를 수 없어요.</p>}
      <div className="meal-chips" role="radiogroup" aria-label="끼니">
        {SLOTS.map((slot) => (
          <Chip key={slot} mode="radio" selected={value === slot} disabled={disabled || isBlocked(slot)} onClick={() => onChange(slot)}>
            {slot}
          </Chip>
        ))}
      </div>
    </>
  )
}
