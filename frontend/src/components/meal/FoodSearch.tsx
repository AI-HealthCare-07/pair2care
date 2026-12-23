// frontend/src/components/meal/FoodSearch.tsx
// "목록에 없어요 → 직접 검색하기" 패널 (api.md 10-8 GET /foods?q=)
// foods(분류 27종 + 검색용 음식) 안에서 고름. 식약처 실시간 검색은 범위 밖(정할 것 19번)

import { useEffect, useState } from 'react'
import { mealsApi } from '../../api/mealsApi'
import { isMealFeatureMissing, MealApiError, type Food } from '../../api/meals'
import Input from '../common/Input'
import { foodName, servingText } from './mealFormat'

const SearchGlyph = () => (
  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden="true">
    <circle cx="11" cy="11" r="6.5" />
    <path d="M16 16l4.5 4.5" />
  </svg>
)

/** 검색을 여는 줄. 후보 카드와 폭, 모서리를 맞추고 바탕색으로 구분함 */
export function FoodSearchButton({ lead, label, onClick }: { lead?: string; label: string; onClick: () => void }) {
  return (
    <button type="button" className="meal-find" onClick={onClick}>
      <span className="meal-find__icon"><SearchGlyph /></span>
      <span className="meal-find__text">
        {lead && <span className="meal-find__lead">{lead}</span>}
        <span className="meal-find__label">{label}</span>
      </span>
      <span className="meal-row__chevron" aria-hidden="true">›</span>
    </button>
  )
}

interface Props {
  onSelect: (food: Food) => void
  onClose: () => void
  /** 검색 API가 서버에 아직 없음(404). 다시 그려도 바뀌지 않는 함수로 넘겨야 검색이 되풀이되지 않음 */
  onUnavailable: () => void
}

export default function FoodSearch({ onSelect, onClose, onUnavailable }: Props) {
  const [query, setQuery] = useState('')
  const [foods, setFoods] = useState<Food[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  // 입력이 멈춘 뒤 0.25초에 검색. 처음(빈 입력)에는 바로 전체 목록
  useEffect(() => {
    let cancelled = false
    const timer = setTimeout(async () => {
      try {
        const items = await mealsApi.listFoods(query.trim() || undefined)
        if (!cancelled) {
          setFoods(items)
          setError(null)
        }
      } catch (err) {
        if (cancelled) return
        if (isMealFeatureMissing(err)) onUnavailable()
        else setError(err instanceof MealApiError ? err.message : '음식 목록을 불러오지 못했어요.')
      }
    }, query ? 250 : 0)
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [query, onUnavailable])

  const keyword = query.trim()

  return (
    <section className="meal-search" aria-labelledby="meal-search-title">
      <div className="meal-search__head">
        <h2 id="meal-search-title" className="meal-search__title">음식 검색</h2>
        <button type="button" className="meal-search__close" onClick={onClose} aria-label="검색 닫기">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
            <path d="M6 6l12 12M18 6L6 18" />
          </svg>
        </button>
      </div>
      <Input
        className="meal-search__field"
        label="음식 이름"
        hideLabel
        type="search"
        enterKeyHint="search"
        value={query}
        placeholder="예: 고등어구이"
        onChange={(e) => setQuery(e.target.value)}
        trailing={<span className="meal-search__glyph"><SearchGlyph /></span>}
        autoFocus
      />

      {error && (
        <p className="meal-status meal-status--error" role="alert">
          {error}
        </p>
      )}
      {!foods && !error && <p className="meal-status" role="status">음식 목록을 불러오고 있어요.</p>}
      {foods && !error && (
        <>
          <div role="status">
            {foods.length > 0 ? (
              <p className="meal-search__count">
                {keyword ? '검색 결과' : '전체 음식'} <strong>{foods.length}개</strong>
              </p>
            ) : (
              <div className="meal-search__empty">
                <p className="meal-search__empty-title">찾는 음식이 없어요</p>
                <p className="meal-search__empty-desc">이름을 짧게 줄이거나<br />비슷한 음식으로 검색해 보세요.</p>
              </div>
            )}
          </div>
          {foods.length > 0 && (
            <ul className="meal-search__list">
              {foods.map((f) => (
                <li key={f.id}>
                  <button type="button" className="meal-search__item" onClick={() => onSelect(f)}>
                    <span className="meal-search__name">{foodName(f)}</span>
                    <span className="meal-search__detail">{servingText(f.serving_size, f.serving_unit, f.kcal)}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </section>
  )
}
