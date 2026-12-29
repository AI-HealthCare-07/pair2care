// frontend/src/components/meal/ExtraFoods.tsx
// 같이 먹은 밥(하나만)과 반찬(여러 개) 고르기. 안 골라도 저장할 수 있음

import Chip from '../common/Chip'
import { toggleExtra, type ExtraOptions } from './mealExtras'

interface Props {
  options: ExtraOptions
  value: number[]
  /** 고른 음식이 이미 밥이면 밥 버튼을 숨김 */
  hideRice: boolean
  disabled: boolean
  onChange: (ids: number[]) => void
}

export default function ExtraFoods({ options, value, hideRice, disabled, onChange }: Props) {
  const groups = [
    { name: '밥', foods: hideRice ? [] : options.rice },
    { name: '반찬', foods: options.sides },
  ].filter(({ foods }) => foods.length > 0)
  if (groups.length === 0) return null
  return (
    <>
      <h2 className="meal-section">같이 먹은 밥과 반찬이 있나요?</h2>
      <p className="meal-section__desc">고르면 1인분씩 더해서 계산해요. 없으면 그냥 넘어가도 돼요.</p>
      {groups.map(({ name, foods }) => (
        <div key={name} className="meal-extras" role="group" aria-label={`같이 먹은 ${name}`}>
          <span className="meal-extras__name" aria-hidden="true">
            {name}
          </span>
          <div className="meal-extras__chips">
            {foods.map((food) => (
              <Chip
                key={food.id}
                selected={value.includes(food.id)}
                disabled={disabled}
                onClick={() => onChange(toggleExtra(value, food.id, options))}
              >
                {food.name}
              </Chip>
            ))}
          </div>
        </div>
      ))}
    </>
  )
}
