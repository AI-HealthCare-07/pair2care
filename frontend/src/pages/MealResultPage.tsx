// frontend/src/pages/MealResultPage.tsx
// S-23 영양 결과 (Figma M11 영양 피드백) · REQ-FOOD-003 · api.md 10-4 응답의 feedback(10-9)
//  - 음식을 고른 끼니만 (아직이면 S-22로 보냄). 저장은 S-22에서 끝났으니 아래 버튼은 "확인"
//  - 강조 카드: MEAL_HIGH·DAILY_OVER 항목만 (focus 먼저). 막대는 이 끼니의 하루 기준치 대비 %
//  - "다음 끼니에 바꿀 한 가지"(Figma 💡 카드)는 11장 LLM 추천(김민준) API가 생기면 붙임
//  - watch(진단 없이 예측 주의·높음): 영양 목록 이름 옆에 회색 "참고"만. 강조 색·이유 문구·강조 카드 없음 (api.md 10-9, 정할 것 29)

import { useCallback, useEffect, useState } from 'react'
import { Navigate, useLocation, useNavigate, useParams } from 'react-router-dom'
import { mealsApi } from '../api/mealsApi'
import { MealApiError, type MealDetail } from '../api/meals'
import Button from '../components/common/Button'
import MedicalNotice from '../components/common/MedicalNotice'
import TopBar from '../components/common/TopBar'
import DeleteMealButton from '../components/meal/DeleteMealButton'
import {
  NUTRIENT_LABEL,
  NUTRIENT_UNIT,
  formatAmount,
  formatPercent,
  highlights,
  nutrientTone,
  portionLabel,
  sortedItems,
} from '../components/meal/mealFeedback'
import { dayFromState, mealListPath, mealToday } from '../components/meal/mealDays'
import { extraFoodNames } from '../components/meal/mealExtras'
import { foodName } from '../components/meal/mealFormat'
import Skeleton from '../components/common/Skeleton'
import '../components/meal/meal.css'
import MealLoadError from '../components/meal/MealLoadError'

export default function MealResultPage() {
  const navigate = useNavigate()
  const location = useLocation()
  const { id } = useParams()
  const mealId = Number(id)
  const [meal, setMeal] = useState<MealDetail | null>(null)
  const [error, setError] = useState<string | null>(null)

  const [attempt, setAttempt] = useState(0) // 다시 시도. effect로 불러야 다른 식단으로 옮겼을 때 늦은 응답을 버림

  const load = useCallback(() => {
    let ignore = false
    mealsApi
      .getMeal(mealId)
      .then((res) => {
        if (!ignore) setMeal(res)
      })
      .catch((err) => {
        if (!ignore) setError(err instanceof MealApiError ? err.message : '식단을 불러오지 못했어요.')
      })
    return () => {
      ignore = true
    }
  }, [mealId])

  useEffect(() => {
    if (!Number.isInteger(mealId)) return
    return load()
  }, [mealId, load, attempt])

  // 이 식단의 날짜 목록으로. 못 불러왔으면 목록에서 보던 날짜, 그것도 없으면 오늘
  const day = meal?.eaten_at ?? dayFromState(location.state)
  const listPath = mealListPath(day, mealToday())
  const goList = () => navigate(listPath)

  if (!Number.isInteger(mealId) || error || !meal) {
    return (
      <div className="meal-screen">
        <TopBar title="영양 결과" onBack={goList} />
        <div className="meal-screen__body">
          {Number.isInteger(mealId) && !error ? (
            <Skeleton card label="영양 결과를 불러오고 있어요." lines={[45, 90, 90, 90, 90]} />
          ) : (
            <MealLoadError
              message={error}
              onRetry={Number.isInteger(mealId) ? () => { setError(null); setAttempt((count) => count + 1) } : undefined}
              onList={goList}
            />
          )}
        </div>
      </div>
    )
  }

  // 아직 음식을 안 고른 끼니 → 고르기 화면(S-22)으로
  if (!meal.food || !meal.feedback) return <Navigate to={`/records/meals/${meal.id}`} replace state={{ day }} />

  const { feedback, nutrients } = meal
  const cards = highlights(feedback)
  const extras = extraFoodNames(meal.extra_foods)
  const kcal = nutrients?.kcal
  const protein = nutrients?.protein_g

  return (
    <div className="meal-screen">
      {/* name은 식약처 이름(예: 육개장_간편조리세트_닭개장)이라 목록·S-22처럼 분류 모델 이름을 먼저 씀 (#183 리뷰: 제목 넘침) */}
      <TopBar title={`${foodName(meal.food)} ${portionLabel(meal.portion)}`} onBack={goList} />
      <div className="meal-screen__body meal-result">
        <p className="meal-result__kcal">
          {kcal == null ? (
            '열량 정보 없음'
          ) : (
            <>
              약 <strong>{formatAmount(Math.round(kcal))}</strong> <span className="meal-result__unit">kcal</span>
            </>
          )}
        </p>
        {extras && <p className="meal-result__extras">{extras}도 1인분씩 더한 값이에요.</p>}

        {feedback.notice && (
          <p className="meal-notice" role="note">
            {feedback.notice}
          </p>
        )}

        {cards.map((h) => (
          <section key={h.key} className="meal-highlight" aria-labelledby={`meal-highlight-${h.key}`}>
            <h2 id={`meal-highlight-${h.key}`} className="meal-highlight__title">
              {h.title}
            </h2>
            <p className="meal-highlight__detail">{h.detail}</p>
          </section>
        ))}

        <section className="meal-card" aria-labelledby="meal-nutrients-title">
          <div className="meal-card__head">
            <h2 id="meal-nutrients-title" className="meal-card__title">
              영양소 (하루 기준치 대비)
            </h2>
          </div>
          <p className="meal-card__hint">{feedback.basis}</p>
          <ul className="meal-nutrients">
            {sortedItems(feedback).map((i) => {
              const tone = nutrientTone(feedback, i.key)
              const focus = tone === 'FOCUS'
              return (
                <li key={i.key} className={`meal-nutrient${focus ? ' meal-nutrient--focus' : ''}`}>
                  <div className="meal-nutrient__row">
                    <span className="meal-nutrient__label">
                      {NUTRIENT_LABEL[i.key]}
                      {tone === 'WATCH' && (
                        <span className="meal-nutrient__watch">
                          참고<span className="ui-visually-hidden"> 항목</span>
                        </span>
                      )}
                    </span>
                    <span className="meal-nutrient__value">
                      {i.meal_value == null || i.meal_percent == null
                        ? '정보 없음'
                        : `${formatAmount(i.meal_value)}${NUTRIENT_UNIT[i.key]} (${formatPercent(i.meal_percent)})`}
                    </span>
                  </div>
                  {i.meal_percent != null && (
                    <div className="meal-bar" aria-hidden="true">
                      <span
                        className={`meal-bar__fill${focus ? ' meal-bar__fill--focus' : ''}`}
                        style={{ width: `${Math.min(i.meal_percent, 100)}%` }}
                      />
                    </div>
                  )}
                </li>
              )
            })}
            <li className="meal-nutrient">
              <div className="meal-nutrient__row">
                <span className="meal-nutrient__label">단백질</span>
                <span className="meal-nutrient__value">{protein == null ? '정보 없음' : `${formatAmount(protein)}g`}</span>
              </div>
            </li>
          </ul>
        </section>

        <MedicalNotice />

        <Button onClick={goList}>확인</Button>
        {/* 저장한 식단을 고치는 길 : 고른 음식, 인분, 끼니가 선택된 채로 S-22가 열림 (12/21 QA 17번) */}
        <Button variant="secondary" onClick={() => navigate(`/records/meals/${meal.id}`, { replace: true, state: { day } })}>
          음식, 인분, 끼니 고치기
        </Button>
        <DeleteMealButton mealId={mealId} listPath={listPath} />
      </div>
    </div>
  )
}
