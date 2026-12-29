// frontend/src/components/meal/mealFeedback.ts
// S-23 영양 결과(Figma M11)에 보일 문구·순서 · api.md 10-9
//  - 문구는 담담하게 "하루 기준치의 ○%예요" (NFR-007). "많아요"·"위험해요"는 쓰지 않음
//  - 강조 카드는 level이 MEAL_HIGH·DAILY_OVER인 항목만, focus(진단 "예") 항목 먼저, 그다음 DAILY_OVER
//  - 부족은 안내하지 않음
//  - watch(진단 없이 예측 주의·높음)는 영양 목록에 회색 "참고"만. 강조 색·이유 문구·강조 카드 없음 (정할 것 29, 예측을 진단처럼 쓰지 않음)

import type { FeedbackItem, FeedbackKey, FeedbackLevel, MealFeedback } from '../../api/meals'

export const NUTRIENT_LABEL: Record<FeedbackKey, string> = { sodium_mg: '나트륨', carbs_g: '탄수화물', sugar_g: '당류' }
const SUBJECT: Record<FeedbackKey, string> = { sodium_mg: '나트륨이', carbs_g: '탄수화물이', sugar_g: '당류가' }
const OBJECT: Record<FeedbackKey, string> = { sodium_mg: '나트륨을', carbs_g: '탄수화물을', sugar_g: '당류를' }
export const NUTRIENT_UNIT: Record<FeedbackKey, string> = { sodium_mg: 'mg', carbs_g: 'g', sugar_g: 'g' }
const CONDITION: Record<FeedbackKey, string> = { sodium_mg: '고혈압이', carbs_g: '당뇨가', sugar_g: '당뇨가' }

/** 영양소 카드 순서 (Figma M11: 나트륨 → 탄수화물 → 당류) */
export const DISPLAY_ORDER: FeedbackKey[] = ['sodium_mg', 'carbs_g', 'sugar_g']

export type NutrientTone = 'FOCUS' | 'WATCH'

/** 영양 목록 한 줄의 표시: focus(진단) 강조 > watch 약한 표시 > 없음 */
export function nutrientTone(feedback: MealFeedback, key: FeedbackKey): NutrientTone | null {
  if (feedback.focus.includes(key)) return 'FOCUS'
  return feedback.watch.includes(key) ? 'WATCH' : null
}

/**
 * 퍼센트를 정수로 반올림해 "%"까지 붙임: 273.7 → "274%", 33.3 → "33%"
 *  - 0보다 크고 1 미만 → "1% 미만" (0%로 보이면 막대와 어긋남)
 *  - 100 초과인데 반올림하면 100 → "101%" ("기준치를 넘었어요" 문장과 맞춤)
 */
export function formatPercent(n: number): string {
  if (n > 0 && n < 1) return '1% 미만'
  const rounded = Math.round(n)
  return `${n > 100 && rounded <= 100 ? 101 : rounded}%`
}

/** 1266.3 → "1,266.3" */
export function formatAmount(n: number): string {
  return n.toLocaleString('ko-KR', { maximumFractionDigits: 1 })
}

/** 0.5 → "0.5인분", 1 → "1인분" */
export function portionLabel(portion: number): string {
  return `${Number(portion)}인분`
}

export function sortedItems(feedback: MealFeedback): FeedbackItem[] {
  return DISPLAY_ORDER.map((key) => feedback.items.find((i) => i.key === key)).filter((i): i is FeedbackItem => !!i)
}

export interface Highlight {
  key: FeedbackKey
  level: Exclude<FeedbackLevel, 'OK'>
  title: string
  detail: string
}

const LEVEL_RANK: Record<Exclude<FeedbackLevel, 'OK'>, number> = { DAILY_OVER: 0, MEAL_HIGH: 1 }

/** 강조 카드 목록: focus 먼저 → DAILY_OVER 먼저 → 화면 순서 */
export function highlights(feedback: MealFeedback): Highlight[] {
  const picked = sortedItems(feedback).filter(
    (i): i is FeedbackItem & { level: 'MEAL_HIGH' | 'DAILY_OVER'; meal_percent: number; percent: number } =>
      (i.level === 'MEAL_HIGH' || i.level === 'DAILY_OVER') && i.meal_percent != null && i.percent != null,
  )
  const isFocus = (k: FeedbackKey) => feedback.focus.includes(k)
  picked.sort((a, b) => Number(isFocus(b.key)) - Number(isFocus(a.key)) || LEVEL_RANK[a.level] - LEVEL_RANK[b.level])

  return picked.map((i) => {
    const reason = isFocus(i.key) ? `설문에 ${CONDITION[i.key]} 있다고 답해서 ${OBJECT[i.key]} 먼저 봤어요. ` : ''
    if (i.level === 'DAILY_OVER') {
      return {
        key: i.key,
        level: i.level,
        // 지난 식단도 이 화면으로 열어서 "오늘"이라 하지 않음
        title: `${SUBJECT[i.key]} 하루 기준치를 넘었어요`,
        detail: `${reason}기록한 끼니까지 합치면 하루 기준치의 ${formatPercent(i.percent)}예요. 이 한 끼는 ${formatPercent(i.meal_percent)}예요.`,
      }
    }
    return {
      key: i.key,
      level: i.level,
      title: `${SUBJECT[i.key]} 하루 기준치의 ${formatPercent(i.meal_percent)}예요`,
      detail: `${reason}이 한 끼가 하루 기준치의 ${formatPercent(i.meal_percent)}예요.`,
    }
  })
}
