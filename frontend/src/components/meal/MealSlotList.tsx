// frontend/src/components/meal/MealSlotList.tsx
// S-21 하루 기록을 아침, 점심, 저녁으로 나눠 보여 주는 칸 (REQ-FOOD-001, api.md 10-3)

import { useEffect, useRef } from 'react'
import type { MealListItem } from '../../api/meals'
import { groupBySlot, rowSummary, type Slot } from './mealSlots'

/** 누른 끼니에 지금 기록할 수 없는 이유 */
export interface SlotNotice {
  slot: Slot
  text: string
}

interface Props {
  items: MealListItem[]
  /** 오늘이면 true: 빈 끼니도 보이고 칸마다 "+ 기록". 지난날은 보기만 해서 기록이 있는 끼니만 */
  canAdd: boolean
  /** 사진을 올리는 중 */
  disabled: boolean
  notice: SlotNotice | null
  onOpen: (item: MealListItem) => void
  onAdd: (slot: Slot) => void
}

export default function MealSlotList({ items, canAdd, disabled, notice, onOpen, onAdd }: Props) {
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
      {notice?.slot === slot && <SlotNoticeText notice={notice} />}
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

/** 칸이 화면 아래쪽에 걸쳐 있으면 안내가 하단 메뉴와 토닥이 버튼에 가리지 않을 만큼만 올림 (meal.css scroll-margin-bottom) */
function SlotNoticeText({ notice }: { notice: SlotNotice }) {
  const ref = useRef<HTMLParagraphElement>(null)
  useEffect(() => {
    ref.current?.scrollIntoView({ block: 'nearest' })
  }, [notice]) // 누를 때마다 새 객체라 같은 끼니를 다시 눌러도 보임
  return (
    <p ref={ref} className="meal-status meal-status--error meal-slot__notice" role="alert">
      {notice.text}
    </p>
  )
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
