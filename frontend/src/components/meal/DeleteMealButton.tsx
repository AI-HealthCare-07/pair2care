// frontend/src/components/meal/DeleteMealButton.tsx
// 식단 기록 지우기 (api.md 10-7). 음식 고르기(S-22)와 영양 결과(S-23) 맨 아래에 같이 씀

import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { MealApiError } from '../../api/meals'
import { mealsApi } from '../../api/mealsApi'
import { useConfirm } from '../common/useConfirm'

type Props = {
  mealId: number
  /** 지운 뒤 갈 목록. 그 식단의 날짜 목록 (mealListPath) */
  listPath: string
  /** 있으면 목록으로 가는 대신 부름 (여러 장을 차례로 고르는 중이면 다음 사진으로) */
  onDeleted?: () => void
  disabled?: boolean
  /** 지우는 동안 다른 버튼을 막게 알려 줌 */
  onBusyChange?: (busy: boolean) => void
}

export default function DeleteMealButton({ mealId, listPath, onDeleted, disabled = false, onBusyChange }: Props) {
  const navigate = useNavigate()
  const [ask, confirmDialog] = useConfirm()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // 지우는 동안 화면을 떠났으면 다음 사진이나 목록으로 끌고 가지 않음
  const mounted = useRef(true)
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  async function handleDelete() {
    if (!(await ask({ message: '이 식단 기록을 지울까요? 사진도 같이 지우고, 되돌릴 수 없어요.', confirmLabel: '지우기' }))) return
    setBusy(true)
    onBusyChange?.(true)
    setError(null)
    try {
      await mealsApi.deleteMeal(mealId)
    } catch (err) {
      // 404는 다른 기기에서 이미 지운 것 → 목록으로
      if (!(err instanceof MealApiError && err.status === 404)) {
        setError('기록을 지우지 못했어요. 잠시 후 다시 시도해 주세요.')
        setBusy(false)
        onBusyChange?.(false)
        return
      }
    }
    if (!mounted.current) return
    if (onDeleted) onDeleted()
    else navigate(listPath, { replace: true })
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
