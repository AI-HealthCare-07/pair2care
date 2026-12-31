// frontend/src/components/meal/ReplaceMealPhoto.tsx
// 음식 고르기(S-22) 사진 아래 "다른 사진으로 바꾸기". 지우고 목록에서 다시 올리지 않아도 되게 (12/23 QA)

import { useEffect, useRef, useState, type ChangeEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { MealApiError, type MealDetail } from '../../api/meals'
import Button from '../common/Button'
import { CameraIcon } from '../common/UiIcons'
import { IMAGE_TYPES, photoFileError } from './mealPhotoFile'
import { replaceInQueue, type MealQueue } from './mealQueue'
import PhotoCropModal from './PhotoCropModal'
import type { Slot } from './mealSlots'
import { replaceMeal } from './replaceMeal'

type Props = {
  meal: Pick<MealDetail, 'id' | 'eaten_at'>
  /** 화면에서 바꾼 끼니. 아직 저장 전이라 새 기록에 이어 줌. 안 바꿨으면 null */
  slot: Slot | null
  disabled: boolean
  /** 여러 장을 차례로 고르는 중이면 새 기록이 같은 순서에 들어감 */
  queue: MealQueue | null
  /** 바꾸는 동안 저장, 지우기를 막게 알려 줌 */
  onBusyChange: (busy: boolean) => void
}

export default function ReplaceMealPhoto({ meal, slot, disabled, queue, onBusyChange }: Props) {
  const navigate = useNavigate()
  const fileRef = useRef<HTMLInputElement>(null)
  const [picked, setPicked] = useState<{ file: File; url: string } | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // 올리는 동안 화면을 떠났으면 새 식단으로 끌고 가지 않음
  const mounted = useRef(true)
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  function handleFile(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0]
    e.target.value = '' // 같은 사진을 다시 골라도 change가 일어나도록
    if (!file) return
    const problem = photoFileError(file)
    setError(problem)
    if (!problem) setPicked({ file, url: URL.createObjectURL(file) })
  }

  function closeCrop() {
    if (picked) URL.revokeObjectURL(picked.url)
    setPicked(null)
  }

  async function handleReplace(file: File) {
    closeCrop()
    setError(null)
    setBusy(true)
    onBusyChange(true)
    try {
      const { mealId, oldRemoved } = await replaceMeal(meal, file, slot)
      if (!mounted.current) return
      navigate(`/records/meals/${mealId}`, {
        replace: true,
        state: { day: meal.eaten_at, oldMealLeft: !oldRemoved, queue: queue ? replaceInQueue(queue.mealIds, meal.id, mealId) : undefined },
      })
    } catch (err) {
      setError(err instanceof MealApiError ? err.message : '사진을 바꾸지 못했어요. 잠시 후 다시 시도해 주세요.')
      setBusy(false)
      onBusyChange(false)
    }
  }

  return (
    <div className="meal-replace">
      <Button variant="secondary" fullWidth onClick={() => fileRef.current?.click()} loading={busy} disabled={disabled}>
        {busy ? (
          '사진을 바꾸고 있어요'
        ) : (
          <span className="ui-icon-label">
            <CameraIcon />
            다른 사진으로 바꾸기
          </span>
        )}
      </Button>
      <input ref={fileRef} type="file" accept={IMAGE_TYPES.join(',')} onChange={handleFile} hidden />
      {picked && (
        <PhotoCropModal file={picked.file} url={picked.url} onDone={(file) => void handleReplace(file)} onClose={closeCrop} />
      )}
      {error && (
        <p className="meal-status meal-status--error" role="alert">
          {error}
        </p>
      )}
    </div>
  )
}
