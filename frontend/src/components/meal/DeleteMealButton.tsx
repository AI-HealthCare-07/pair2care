// frontend/src/components/meal/DeleteMealButton.tsx
// 식단 기록 지우기 (api.md 10-7). 음식 고르기(S-22)와 영양 결과(S-23) 맨 아래에 같이 씀

import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { MealApiError } from '../../api/meals'
import { mealsApi } from '../../api/mealsApi'
import { useConfirm } from '../common/useConfirm'

type Props = {
  mealId: number
  /** 지운 뒤 갈 목록. 그 식단의 날짜 목록 (mealListPath) */
  listPath: string
  disabled?: boolean
}

export default function DeleteMealButton({ mealId, listPath, disabled = false }: Props) {
  const navigate = useNavigate()
  const [ask, confirmDialog] = useConfirm()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function handleDelete() {
    if (!(await ask({ message: '이 식단 기록을 지울까요? 사진도 같이 지우고, 되돌릴 수 없어요.', confirmLabel: '지우기' }))) return
    setBusy(true)
    setError(null)
    try {
      await mealsApi.deleteMeal(mealId)
    } catch (err) {
      // 404는 다른 기기에서 이미 지운 것 → 목록으로
      if (!(err instanceof MealApiError && err.status === 404)) {
        setError('기록을 지우지 못했어요. 잠시 후 다시 시도해 주세요.')
        setBusy(false)
        return
      }
    }
    navigate(listPath, { replace: true })
  }

  return (
    <div className="meal-delete">
      <button type="button" className="meal-delete__button" onClick={() => void handleDelete()} disabled={disabled || busy}>
        {busy ? '지우고 있어요' : '이 기록 지우기'}
      </button>
      {error && (
        <p className="meal-status meal-status--error" role="alert">
          {error}
        </p>
      )}
      {confirmDialog}
    </div>
  )
}
