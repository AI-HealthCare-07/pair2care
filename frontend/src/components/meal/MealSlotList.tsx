// frontend/src/components/meal/MealSlotList.tsx
// S-21 하루 기록을 아침, 점심, 저녁으로 나눠 보여 주는 칸 (REQ-FOOD-001, api.md 10-3)

import type { MealListItem } from '../../api/meals'
import { groupBySlot, rowSummary, type Slot } from './mealSlots'

interface Props {
  items: MealListItem[]
  /** 오늘이면 true: 빈 끼니도 보이고 칸마다 "+ 기록". 지난날은 보기만 해서 기록이 있는 끼니만 */
  canAdd: boolean
  /** 사진을 올리는 중 */
  disabled: boolean
  onOpen: (item: MealListItem) => void
  onAdd: (slot: Slot) => void
}

export default function MealSlotList({ items, canAdd, disabled, onOpen, onAdd }: Props) {
  const groups = groupBySlot(items).filter((group) => canAdd || group.items.length > 0)
  return groups.map(({ slot, items: slotItems, kcal }) => (
    <section key={slot} className="meal-slot">
      <div className="meal-slot__head">
        <h3 className="meal-slot__name">{slot}</h3>
        {kcal !== undefined && <span className="meal-slot__kcal">{kcal === null ? '정보 없음' : `${Math.round(kcal)} kcal`}</span>}
        {canAdd && (
          <button type="button" className="meal-slot__add" aria-label={`${slot} + 기록`} onClick={() => onAdd(slot)} disabled={disabled}>
            + 기록
          </button>
        )}
      </div>
      {slotItems.length === 0 ? (
        <p className="meal-slot__empty">아직 기록하지 않았어요</p>
      ) : (
        <ul className="meal-list">
          {slotItems.map((item) => (
            <li key={item.id}>
              <MealRow item={item} onOpen={onOpen} />
            </li>
          ))}
        </ul>
      )}
    </section>
  ))
}

function MealRow({ item, onOpen }: { item: MealListItem; onOpen: (item: MealListItem) => void }) {
  const { title, extras, picked, kcal } = rowSummary(item)
  return (
    <button type="button" className="meal-row" onClick={() => onOpen(item)}>
      <span className="meal-row__main">
        <span className="meal-row__title">{title}</span>
        {extras && <span className="meal-row__extras">+ {extras}</span>}
      </span>
      <span className="meal-row__side">
        {picked &&
          (kcal === null ? (
            <span>정보 없음</span>
          ) : (
            <>
              <span className="meal-row__kcal">{Math.round(kcal)}</span> <span>kcal</span>
            </>
          ))}
        <span className="meal-row__chevron" aria-hidden="true">
          ›
        </span>
      </span>
    </button>
  )
}
